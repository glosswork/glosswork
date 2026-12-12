"""AC4 of change 61: the token endpoint. Codes are single use, PKCE binds them, refresh
tokens rotate with a 60-second grace for the client's own races, and every answer carries
``Cache-Control: no-store``."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from glosswork.services import oauth as oauth_module
from glosswork.timeutil import utc_now
from tests.conftest import make_actor
from tests.oauth_support import (
    CHATGPT,
    CLAUDE,
    browser,
    connect,
    exchange,
    make_person,
    mcp,
    oauth_app,
    refresh,
    services_of,
)


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    return oauth_app(tmp_path / "data")


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with browser(app) as test_client:
        yield test_client


def _works(client: TestClient, access_token: str) -> bool:
    return mcp(client, access_token, "tools/list", {}).status_code == 200


def _pair(client: TestClient, app: FastAPI) -> dict[str, Any]:
    person = make_person(services_of(app))
    connected = connect(client, person)
    response = exchange(client, connected)
    assert response.status_code == 200, response.text
    client.cookies.clear()
    body: dict[str, Any] = response.json()
    return body


def test_a_json_body_is_refused_and_a_form_body_accepted(client: TestClient, app: FastAPI) -> None:
    person = make_person(services_of(app))
    connected = connect(client, person)
    as_json = client.post(
        "/api/v1/oauth/token",
        json={
            "grant_type": "authorization_code",
            "code": connected.code,
            "client_id": CLAUDE.client_id,
            "redirect_uri": CLAUDE.redirect_uri,
            "code_verifier": connected.verifier,
        },
    )
    assert as_json.status_code == 400
    assert as_json.json()["error"] == "invalid_request"
    assert as_json.headers["cache-control"] == "no-store"
    as_form = exchange(client, connected)
    assert as_form.status_code == 200
    assert as_form.headers["cache-control"] == "no-store"
    body = as_form.json()
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == 3600
    assert body["access_token"].startswith("gw_oat_")
    assert body["refresh_token"].startswith("gw_ort_")


def test_a_code_is_single_use_and_its_reuse_revokes_the_grant(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    connected = connect(client, person)
    first = exchange(client, connected)
    assert first.status_code == 200
    second = exchange(client, connected)
    assert second.status_code == 400
    assert second.json() == {
        "error": "invalid_grant",
        "error_description": "This sign-in code was already used or has expired. "
        "Connect again from the app.",
    }
    assert second.headers["cache-control"] == "no-store"
    assert not _works(client, first.json()["access_token"])
    assert refresh(client, first.json()["refresh_token"]).status_code == 400


def test_two_concurrent_exchanges_of_one_code_produce_one_token(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    connected = connect(client, person)
    service = services_of(app).oauth
    form = {
        "grant_type": "authorization_code",
        "code": connected.code,
        "client_id": CLAUDE.client_id,
        "redirect_uri": CLAUDE.redirect_uri,
        "code_verifier": connected.verifier,
    }
    results: list[str] = []
    barrier = threading.Barrier(2)

    def run() -> None:
        barrier.wait()
        try:
            service.exchange(form, "race")
            results.append("token")
        except oauth_module.OAuthTokenError as exc:
            results.append(exc.error)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["invalid_grant", "token"]


def test_a_pkce_mismatch_is_refused(client: TestClient, app: FastAPI) -> None:
    person = make_person(services_of(app))
    connected = connect(client, person)
    response = exchange(client, connected, code_verifier="x" * 50)
    assert response.status_code == 400
    assert response.json()["error_description"] == "The code verifier does not match."


def test_a_code_for_another_app_or_return_address_is_refused(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    connected = connect(client, person)
    wrong_app = exchange(client, connected, CHATGPT)
    assert wrong_app.json()["error_description"] == (
        "The code does not match this app or its return address."
    )
    assert exchange(client, connected).status_code == 200


def test_a_resource_differing_from_the_codes_is_invalid_target(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    connected = connect(client, person)
    response = exchange(client, connected, resource="https://elsewhere.example.com/mcp")
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_target"


def test_a_refresh_from_another_client_is_refused(client: TestClient, app: FastAPI) -> None:
    pair = _pair(client, app)
    response = refresh(client, pair["refresh_token"], CHATGPT)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_grant"
    assert refresh(client, pair["refresh_token"]).status_code == 200


def test_refresh_rotates(client: TestClient, app: FastAPI) -> None:
    pair = _pair(client, app)
    rotated = refresh(client, pair["refresh_token"])
    assert rotated.status_code == 200
    new = rotated.json()
    assert new["refresh_token"] != pair["refresh_token"]
    assert new["access_token"] != pair["access_token"]
    assert _works(client, new["access_token"])
    assert refresh(client, new["refresh_token"]).status_code == 200


def test_the_same_refresh_token_within_the_grace_returns_a_working_pair(
    client: TestClient, app: FastAPI
) -> None:
    pair = _pair(client, app)
    first = refresh(client, pair["refresh_token"]).json()
    second = refresh(client, pair["refresh_token"])
    assert second.status_code == 200
    again = second.json()
    assert _works(client, first["access_token"])
    assert _works(client, again["access_token"])
    assert refresh(client, first["refresh_token"]).status_code == 200
    assert refresh(client, again["refresh_token"]).status_code == 200


def test_the_same_refresh_token_after_the_grace_revokes_the_grant(
    client: TestClient, app: FastAPI
) -> None:
    pair = _pair(client, app)
    first = refresh(client, pair["refresh_token"]).json()
    later = utc_now() + timedelta(seconds=oauth_module.REFRESH_REUSE_GRACE_SECONDS + 1)
    with pytest.raises(oauth_module.OAuthTokenError) as refused:
        services_of(app).oauth.exchange(
            {
                "grant_type": "refresh_token",
                "refresh_token": pair["refresh_token"],
                "client_id": CLAUDE.client_id,
            },
            "late",
            now=later,
        )
    assert refused.value.error == "invalid_grant"
    assert not _works(client, first["access_token"])
    assert refresh(client, first["refresh_token"]).status_code == 400


def test_a_code_exchanged_after_the_person_was_deactivated_is_invalid_grant(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    connected = connect(client, person)
    services_of(app).principals.deactivate_principal(make_actor(), person.id)
    response = exchange(client, connected)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_grant"


def test_an_expired_code_and_an_expired_refresh_token_are_refused(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    connected = connect(client, person)
    service = services_of(app).oauth
    late = utc_now() + timedelta(seconds=oauth_module.CODE_TTL_SECONDS + 1)
    form = {
        "grant_type": "authorization_code",
        "code": connected.code,
        "client_id": CLAUDE.client_id,
        "redirect_uri": CLAUDE.redirect_uri,
        "code_verifier": connected.verifier,
    }
    with pytest.raises(oauth_module.OAuthTokenError):
        service.exchange(form, "late", now=late)
    pair = service.exchange(form, "now")
    with pytest.raises(oauth_module.OAuthTokenError):
        service.exchange(
            {
                "grant_type": "refresh_token",
                "refresh_token": pair.refresh_token,
                "client_id": CLAUDE.client_id,
            },
            "late",
            now=utc_now() + timedelta(days=31),
        )


def test_an_access_token_expires_after_an_hour(client: TestClient, app: FastAPI) -> None:
    pair = _pair(client, app)
    row = services_of(app).tokens.resolve_secret(pair["access_token"])
    assert row is not None and row.expires_at is not None
    from glosswork.timeutil import parse_datetime

    lifetime = parse_datetime(row.expires_at) - parse_datetime(row.created_at)
    assert lifetime == timedelta(seconds=3600)


def test_an_unknown_grant_type_and_a_repeated_parameter_are_refused(client: TestClient) -> None:
    unknown = client.post("/api/v1/oauth/token", data={"grant_type": "password"})
    assert unknown.json()["error"] == "unsupported_grant_type"
    repeated = client.post(
        "/api/v1/oauth/token",
        content="grant_type=refresh_token&grant_type=refresh_token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert repeated.json()["error"] == "invalid_request"
