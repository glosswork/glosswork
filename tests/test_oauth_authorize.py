"""AC3 of change 61: the authorize request, the consent screen's API and its defences."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from glosswork.actor import ActorContext
from glosswork.services import oauth as oauth_module
from tests.conftest import make_actor
from tests.oauth_support import (
    BASE,
    CHATGPT,
    CLAUDE,
    authorize_params,
    browser,
    decide,
    make_person,
    oauth_app,
    query_of,
    services_of,
    sign_in,
    start,
)

C8 = "This connection request has expired. Go back to the app and click Connect again."


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    return oauth_app(tmp_path / "data")


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with browser(app) as test_client:
        yield test_client


def test_an_unknown_app_is_shown_a_page_and_never_redirected(client: TestClient) -> None:
    response = client.get(
        "/api/v1/oauth/authorize",
        params=authorize_params(client_id="https://evil.example.com/client.json"),
    )
    assert response.status_code == 400
    assert "location" not in response.headers
    assert response.headers["content-type"].startswith("text/html")
    assert "connects by sign-in only to Claude (claude.ai) and ChatGPT" in response.text


def test_a_bad_return_address_is_shown_a_page_and_never_redirected(client: TestClient) -> None:
    response = client.get(
        "/api/v1/oauth/authorize",
        params=authorize_params(redirect_uri="https://claude.ai/api/mcp/auth_callback/evil"),
    )
    assert response.status_code == 400
    assert "location" not in response.headers
    assert "does not recognize" in response.text


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"resource": "https://elsewhere.example.com/mcp"}, "invalid_target"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"code_challenge_method": None}, "invalid_request"),
        ({"code_challenge": "too-short"}, "invalid_request"),
        ({"response_type": "token"}, "unsupported_response_type"),
    ],
)
def test_every_other_refusal_redirects_with_error_state_and_iss(
    client: TestClient, overrides: dict[str, str | None], error: str
) -> None:
    params = authorize_params(**overrides)
    response = client.get("/api/v1/oauth/authorize", params=params)
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(CLAUDE.redirect_uri + "?")
    query = query_of(location)
    assert query["error"] == error
    assert query["state"] == params["state"]
    assert query["iss"] == BASE


def test_iss_is_the_metadata_issuer_byte_for_byte(client: TestClient, app: FastAPI) -> None:
    issuer = client.get("/.well-known/oauth-authorization-server").json()["issuer"]
    response = client.get(
        "/api/v1/oauth/authorize", params=authorize_params(code_challenge_method="plain")
    )
    assert query_of(response.headers["location"])["iss"] == issuer
    person = make_person(services_of(app))
    csrf = sign_in(client)
    request_id = start(client, authorize_params())
    approved = decide(client, request_id, csrf, person.id).json()["redirect_to"]
    assert query_of(approved)["iss"] == issuer


def test_a_resource_differing_only_in_host_case_or_trailing_slash_is_accepted(
    client: TestClient,
) -> None:
    for resource in ("http://LOCALHOST/mcp", f"{BASE}/mcp/"):
        start(client, authorize_params(resource=resource))
    start(client, authorize_params(resource=None))


def test_a_missing_state_is_refused(client: TestClient) -> None:
    response = client.get("/api/v1/oauth/authorize", params=authorize_params(state=None))
    assert query_of(response.headers["location"])["error"] == "invalid_request"


def test_the_request_lands_on_the_consent_screen_with_its_binder_cookie(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/oauth/authorize", params=authorize_params())
    assert response.status_code == 302
    assert response.headers["location"].startswith("/workspace/connect/")
    cookie = next(
        h for h in response.headers.get_list("set-cookie") if h.startswith("gw_oauth_req=")
    )
    assert "HttpOnly" in cookie
    assert "Path=/api/v1/oauth/requests" in cookie
    assert "samesite=lax" in cookie.lower()


def test_the_consent_screen_reads_the_app_and_the_person(client: TestClient, app: FastAPI) -> None:
    person = make_person(services_of(app))
    sign_in(client)
    request_id = start(client, authorize_params(CHATGPT))
    response = client.get(f"/api/v1/oauth/requests/{request_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["client"] == {"label": "chatgpt", "name": "ChatGPT", "host": "chatgpt.com"}
    assert body["principal"]["id"] == person.id
    assert body["principal"]["email"] == "member@example.com"


def test_a_bearer_token_cannot_approve(client: TestClient, app: FastAPI) -> None:
    person = make_person(services_of(app))
    request_id = start(client, authorize_params())
    token = services_of(app).tokens.mint(
        make_actor(),
        name="agent",
        scope="write",
        principal_id=person.id,
    )
    response = client.post(
        f"/api/v1/oauth/requests/{request_id}/decision",
        json={"approve": True, "principal_id": person.id},
        headers={"Authorization": f"Bearer {token.plaintext}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["details"]["required_auth_method"] == "session"


def test_a_decision_without_the_csrf_header_is_refused(client: TestClient, app: FastAPI) -> None:
    person = make_person(services_of(app))
    sign_in(client)
    request_id = start(client, authorize_params())
    response = client.post(
        f"/api/v1/oauth/requests/{request_id}/decision",
        json={"approve": True, "principal_id": person.id},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_a_request_without_its_binder_cookie_shows_c8_and_mints_nothing(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    csrf = sign_in(client)
    request_id = start(client, authorize_params())
    client.cookies.delete("gw_oauth_req", path="/api/v1/oauth/requests")
    client.cookies.delete("gw_oauth_req")
    read = client.get(f"/api/v1/oauth/requests/{request_id}")
    assert read.status_code == 409
    assert read.json()["error"]["message"] == C8
    decided = decide(client, request_id, csrf, person.id)
    assert decided.status_code == 409
    assert services_of(app).oauth.list_grants(_session_actor(person.id)) == []


def test_another_browsers_binder_shows_c8(client: TestClient, app: FastAPI) -> None:
    """A consent link copied out of one browser and opened in another can mint nothing.
    The second browser is the same cookie jar after its own authorize replaced the binder:
    what it holds is a binder, just not the one this request was opened with."""
    person = make_person(services_of(app))
    forwarded = start(client, authorize_params())  # the sender's request
    start(client, authorize_params())  # the recipient's own binder replaces the sender's
    csrf = sign_in(client)
    assert client.get(f"/api/v1/oauth/requests/{forwarded}").status_code == 409
    assert decide(client, forwarded, csrf, person.id).status_code == 409


def test_a_request_decided_twice_mints_one_code(client: TestClient, app: FastAPI) -> None:
    person = make_person(services_of(app))
    csrf = sign_in(client)
    request_id = start(client, authorize_params())
    binder = client.cookies.get("gw_oauth_req")
    first = decide(client, request_id, csrf, person.id)
    assert first.status_code == 200
    client.cookies.set("gw_oauth_req", binder or "", path="/api/v1/oauth/requests")
    second = decide(client, request_id, csrf, person.id)
    assert second.status_code == 409
    assert len(services_of(app).oauth.list_grants(_session_actor(person.id))) == 1


def test_a_decision_naming_another_person_is_refused(client: TestClient, app: FastAPI) -> None:
    person = make_person(services_of(app))
    other = make_person(services_of(app), "other@example.com")
    csrf = sign_in(client)
    request_id = start(client, authorize_params())
    response = decide(client, request_id, csrf, other.id)
    assert response.status_code == 409
    assert "someone else" in response.json()["error"]["message"]
    assert services_of(app).oauth.list_grants(_session_actor(person.id)) == []


def test_cancel_returns_access_denied(client: TestClient, app: FastAPI) -> None:
    person = make_person(services_of(app))
    csrf = sign_in(client)
    params = authorize_params()
    request_id = start(client, params)
    response = decide(client, request_id, csrf, person.id, approve=False)
    query = query_of(response.json()["redirect_to"])
    assert query["error"] == "access_denied"
    assert query["state"] == params["state"]
    assert query["iss"] == BASE
    assert "code" not in query


def test_consent_is_asked_again_when_a_grant_already_exists(
    client: TestClient, app: FastAPI
) -> None:
    person = make_person(services_of(app))
    csrf = sign_in(client)
    first = start(client, authorize_params())
    assert decide(client, first, csrf, person.id).status_code == 200
    again = client.get("/api/v1/oauth/authorize", params=authorize_params())
    assert again.headers["location"].startswith("/workspace/connect/")


def test_the_connect_writes_one_audit_event_as_the_person(client: TestClient, app: FastAPI) -> None:
    from sqlalchemy import text

    person = make_person(services_of(app))
    csrf = sign_in(client)
    decide(client, start(client, authorize_params()), csrf, person.id)
    with services_of(app).principals._db.read() as conn:
        rows = conn.execute(
            text(
                "SELECT principal_id, auth_method, surface, action, note FROM audit_events "
                "WHERE entity_type = 'oauth_grant'"
            )
        ).all()
    assert [tuple(r) for r in rows] == [
        (person.id, "session", "ui", "create", "connected Claude (claude.ai)")
    ]


def test_the_per_source_limit(client: TestClient) -> None:
    for _ in range(oauth_module.AUTHORIZE_PER_SOURCE):
        start(client, authorize_params())
    response = client.get("/api/v1/oauth/authorize", params=authorize_params())
    assert query_of(response.headers["location"])["error"] == "temporarily_unavailable"


def test_the_global_cap(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oauth_module, "MAX_PENDING_REQUESTS", 2)
    start(client, authorize_params())
    start(client, authorize_params())
    response = client.get("/api/v1/oauth/authorize", params=authorize_params())
    assert query_of(response.headers["location"])["error"] == "temporarily_unavailable"


@pytest.mark.parametrize(
    "path", ["/workspace/connect/x", "/api/v1/oauth/authorize", "/api/v1/oauth/requests/x"]
)
def test_the_consent_paths_cannot_be_framed(client: TestClient, path: str) -> None:
    response = client.get(path, params=authorize_params())
    assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert response.headers["x-frame-options"] == "DENY"


def test_other_paths_keep_their_headers(client: TestClient) -> None:
    response = client.get("/api/v1/auth/modes")
    assert "content-security-policy" not in response.headers
    assert "x-frame-options" not in response.headers


def test_the_request_id_and_token_endpoints_need_no_credential(client: TestClient) -> None:
    assert client.get("/api/v1/oauth/authorize", params=authorize_params()).status_code == 302
    assert client.post("/api/v1/oauth/token", data={}).status_code == 400
    assert client.get("/api/v1/oauth/requests/x").status_code == 401


def _session_actor(principal_id: str) -> ActorContext:
    return ActorContext(
        principal_id=principal_id,
        principal_type="user",
        agent_label_id=None,
        auth_method="session",
        surface="ui",
        request_id="test",
        scope="write",
    )
