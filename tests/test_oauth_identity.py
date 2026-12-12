"""AC6 of change 61: a token issued by sign-in is the person's. Their principal, role and
grants apply; the workspace can take it back; and it reaches ``/mcp`` only."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.conftest import make_actor
from tests.oauth_support import (
    TYPE_KEY,
    browser,
    call_tool,
    grant,
    last_record_event,
    make_person,
    make_type,
    mcp,
    oauth_app,
    refresh,
    services_of,
    sign_in,
    tokens_for,
)

C3 = (
    "This sign-in is for this workspace's MCP endpoint only. Use a personal access token "
    "for the REST API."
)


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    return oauth_app(tmp_path / "data")


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with browser(app) as test_client:
        yield test_client


def _create(client: TestClient, token: str, title: str, key: str = TYPE_KEY) -> dict[str, Any]:
    response = call_tool(
        client, token, "create_record", {"object_type": key, "values": {"title": title}}
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _ok(body: dict[str, Any]) -> bool:
    return "result" in body and not body["result"].get("isError", False)


def test_a_write_carries_the_persons_name_and_the_apps_label(
    client: TestClient, app: FastAPI
) -> None:
    services = services_of(app)
    make_type(services)
    person = make_person(services)
    grant(services, person, "write")
    pair = tokens_for(client, person)
    assert _ok(_create(client, pair["access_token"], "from Claude"))
    assert last_record_event(services) == (person.id, "claude")


def test_a_member_with_no_grant_on_a_type_is_refused_it(client: TestClient, app: FastAPI) -> None:
    services = services_of(app)
    make_type(services)
    person = make_person(services)
    pair = tokens_for(client, person)
    body = _create(client, pair["access_token"], "not allowed")
    assert body["result"]["isError"] is True
    assert body["result"]["structuredContent"]["error"]["code"] in (
        "forbidden",
        "unknown_object_type",
    )


def test_demoting_an_admin_stops_their_existing_token_and_the_next_carries_write(
    client: TestClient, app: FastAPI
) -> None:
    services = services_of(app)
    make_person(services, "second@example.com", role="admin")  # the last-admin guard
    admin = make_person(services, "boss@example.com", role="admin")
    pair = tokens_for(client, admin)
    assert services.tokens.resolve_secret(pair["access_token"]).scope == "admin"  # type: ignore[union-attr]
    services.principals.update_principal(make_actor(), admin.id, role="member")
    assert mcp(client, pair["access_token"], "tools/list", {}).status_code == 401
    rotated = refresh(client, pair["refresh_token"])
    assert rotated.status_code == 200
    row = services.tokens.resolve_secret(rotated.json()["access_token"])
    assert row is not None and row.scope == "write"


def test_deactivation_stops_the_next_call_and_the_next_refresh(
    client: TestClient, app: FastAPI
) -> None:
    services = services_of(app)
    person = make_person(services)
    pair = tokens_for(client, person)
    services.principals.deactivate_principal(make_actor(), person.id)
    assert mcp(client, pair["access_token"], "tools/list", {}).status_code == 401
    refused = refresh(client, pair["refresh_token"])
    assert refused.status_code == 400
    assert refused.json()["error"] == "invalid_grant"


def test_a_password_set_by_an_administrator_stops_the_next_refresh(
    client: TestClient, app: FastAPI
) -> None:
    services = services_of(app)
    person = make_person(services)
    pair = tokens_for(client, person)
    services.principals.set_password(make_actor(), person.id, "another-long-password-1")
    assert mcp(client, pair["access_token"], "tools/list", {}).status_code == 401
    assert refresh(client, pair["refresh_token"]).status_code == 400


def test_disconnect_stops_the_next_call(client: TestClient, app: FastAPI) -> None:
    services = services_of(app)
    person = make_person(services)
    pair = tokens_for(client, person)
    csrf = sign_in(client)
    grants = client.get("/api/v1/oauth/grants").json()["grants"]
    assert [g["client"]["label"] for g in grants] == ["claude"]
    response = client.delete(f"/api/v1/oauth/grants/{grants[0]['id']}", headers={"X-GW-CSRF": csrf})
    assert response.status_code == 200
    assert response.json()["revoked_at"] is not None
    assert mcp(client, pair["access_token"], "tools/list", {}).status_code == 401
    assert refresh(client, pair["refresh_token"]).status_code == 400
    assert client.get("/api/v1/oauth/grants").json()["grants"] == []


def test_an_administrator_sees_and_disconnects_everyones(client: TestClient, app: FastAPI) -> None:
    services = services_of(app)
    person = make_person(services)
    make_person(services, "boss@example.com", role="admin")
    tokens_for(client, person)
    member_csrf = sign_in(client)
    assert client.get("/api/v1/oauth/grants?everyone=true").status_code in (403, 422)
    client.cookies.clear()
    csrf = sign_in(client, "boss@example.com")
    everyone = client.get("/api/v1/oauth/grants?everyone=true").json()["grants"]
    assert [g["principal"]["email"] for g in everyone] == ["member@example.com"]
    response = client.delete(
        f"/api/v1/oauth/grants/{everyone[0]['id']}", headers={"X-GW-CSRF": csrf}
    )
    assert response.status_code == 200
    assert member_csrf


def test_a_member_cannot_disconnect_someone_elses(client: TestClient, app: FastAPI) -> None:
    services = services_of(app)
    owner = make_person(services, "owner@example.com")
    make_person(services)
    tokens_for(client, owner)
    csrf = sign_in(client, "owner@example.com")
    grant_id = client.get("/api/v1/oauth/grants").json()["grants"][0]["id"]
    client.cookies.clear()
    other_csrf = sign_in(client)
    response = client.delete(f"/api/v1/oauth/grants/{grant_id}", headers={"X-GW-CSRF": other_csrf})
    assert response.status_code == 404
    assert csrf


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/api/v1/records/NOT-1"), ("POST", "/api/v1/access-tokens"), ("GET", "/api/v1/me")],
)
def test_the_token_is_refused_on_rest_with_c3(
    client: TestClient, app: FastAPI, method: str, path: str
) -> None:
    person = make_person(services_of(app))
    pair = tokens_for(client, person)
    response = client.request(
        method,
        path,
        headers={"Authorization": f"Bearer {pair['access_token']}"},
        json={"name": "forever", "scope": "write"} if method == "POST" else None,
    )
    assert response.status_code == 401
    assert response.json()["error"]["message"] == C3
    assert services_of(app).tokens.list_tokens(_actor_for(person.id)) == []


def test_oauth_tokens_stay_out_of_the_setup_pages_token_list(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    tokens_for(client, person)
    sign_in(client)
    assert client.get("/api/v1/access-tokens").json() == {"access_tokens": []}


def _actor_for(principal_id: str) -> Any:
    from glosswork.actor import ActorContext

    return ActorContext(
        principal_id=principal_id,
        principal_type="user",
        agent_label_id=None,
        auth_method="session",
        surface="ui",
        request_id="test",
        scope="write",
    )
