"""Shared helpers for the OAuth suites (change 61).

Every app here runs with ``GW_OAUTH_ENABLED`` on and ``GW_BASE_URL=http://localhost``, the
loopback address the startup check allows, and the test client talks to that same origin
so the MCP transport's host check passes. People sign in by password: the authorization
server uses whatever sign-in the workspace has, and the emailed-code path is the e2e
spec's to drive.

No literal here looks like a credential: every token is minted at run time (the
``secrets`` CI job).
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from glosswork.app import create_app
from glosswork.config import Settings
from glosswork.repositories.models import PrincipalRow
from glosswork.services import ServiceBundle
from glosswork.services.oauth_grants import OAUTH_CLIENTS, OAuthClient
from tests.conftest import make_actor

BASE = "http://localhost"
RESOURCE = f"{BASE}/mcp"
CLAUDE: OAuthClient = OAUTH_CLIENTS[0]
CHATGPT: OAuthClient = OAUTH_CLIENTS[1]
PASSWORD = "correct-horse-battery-staple"
JSON_RPC_HEADERS = {"Accept": "application/json, text/event-stream"}
TYPE_KEY = "note"


def oauth_settings(data_dir: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "data_dir": data_dir,
        "embedding_enabled": False,
        "cookie_secure": False,
        "base_url": BASE,
        "oauth_enabled": True,
        "login_max_attempts": 100,
        "login_ip_max_attempts": 1000,
    }
    values.update(overrides)
    return Settings(**values)


def oauth_app(data_dir: Path, **overrides: Any) -> FastAPI:
    return create_app(oauth_settings(data_dir, **overrides))


def browser(app: FastAPI) -> TestClient:
    """A browser: no credential by default, cookies kept, redirects not followed."""
    return TestClient(app, base_url=BASE, follow_redirects=False)


def services_of(app: FastAPI) -> ServiceBundle:
    services: ServiceBundle = app.state.services
    return services


def make_person(
    services: ServiceBundle, email: str = "member@example.com", role: str = "member"
) -> PrincipalRow:
    return services.principals.create_user(
        make_actor(),
        email=email,
        display_name=email.split("@", 1)[0].title(),
        role=role,
        password=PASSWORD,
    )


def make_type(services: ServiceBundle, key: str = TYPE_KEY) -> None:
    services.schema.create_object_type(
        make_actor(),
        key=key,
        name=key.title(),
        name_plural=f"{key.title()}s",
        description=f"A {key} kept by the OAuth suite to prove whose name a write carries.",
        key_prefix=key[:3].upper(),
        fields=[
            {
                "key": "title",
                "name": "Title",
                "type": "short_text",
                "description": "What the note is about, in a few words.",
                "required": True,
            }
        ],
    )


def grant(services: ServiceBundle, person: PrincipalRow, level: str, key: str = TYPE_KEY) -> None:
    services.access.grant(make_actor(), key, person.id, level)


def sign_in(client: TestClient, email: str = "member@example.com") -> str:
    """Sign in by password; returns the CSRF value the SPA would echo."""
    response = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    csrf = client.cookies.get("gw_csrf")
    assert csrf
    return str(csrf)


@dataclass
class Pkce:
    verifier: str
    challenge: str


def pkce() -> Pkce:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return Pkce(verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode())


def authorize_params(app_client: OAuthClient = CLAUDE, **overrides: Any) -> dict[str, str]:
    params: dict[str, Any] = {
        "response_type": "code",
        "client_id": app_client.client_id,
        "redirect_uri": app_client.redirect_uri,
        "code_challenge": pkce().challenge,
        "code_challenge_method": "S256",
        "state": secrets.token_urlsafe(16),
        "resource": RESOURCE,
        "scope": "mcp",
    }
    params.update(overrides)
    return {k: v for k, v in params.items() if v is not None}


def start(client: TestClient, params: dict[str, str]) -> str:
    """Open an authorize request; returns its id from the consent-screen redirect."""
    response = client.get("/api/v1/oauth/authorize", params=params)
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith("/workspace/connect/"), location
    path, _, query = location.partition("?")
    assert query == f"app={_label_of(params)}", location
    return path.rsplit("/", 1)[1]


def decide(
    client: TestClient,
    request_id: str,
    csrf: str,
    principal_id: str,
    *,
    approve: bool = True,
) -> Any:
    return client.post(
        f"/api/v1/oauth/requests/{request_id}/decision",
        json={"approve": approve, "principal_id": principal_id},
        headers={"X-GW-CSRF": csrf},
    )


def query_of(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


@dataclass
class Connected:
    code: str
    verifier: str
    state: str
    redirect: str


def connect(
    client: TestClient, person: PrincipalRow, app_client: OAuthClient = CLAUDE
) -> Connected:
    """The browser half: sign in, authorize, approve. Returns the code the app receives."""
    csrf = sign_in(client, person.email or "")
    challenge = pkce()
    params = authorize_params(app_client, code_challenge=challenge.challenge)
    request_id = start(client, params)
    response = decide(client, request_id, csrf, person.id)
    assert response.status_code == 200, response.text
    redirect = response.json()["redirect_to"]
    query = query_of(redirect)
    return Connected(query["code"], challenge.verifier, query["state"], redirect)


def exchange(
    client: TestClient, connected: Connected, app_client: OAuthClient = CLAUDE, **overrides: Any
) -> Any:
    form: dict[str, Any] = {
        "grant_type": "authorization_code",
        "code": connected.code,
        "client_id": app_client.client_id,
        "redirect_uri": app_client.redirect_uri,
        "code_verifier": connected.verifier,
        "resource": RESOURCE,
    }
    form.update(overrides)
    return client.post("/api/v1/oauth/token", data={k: v for k, v in form.items() if v is not None})


def refresh(
    client: TestClient, refresh_token: str, app_client: OAuthClient = CLAUDE, **overrides: Any
) -> Any:
    form: dict[str, Any] = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": app_client.client_id,
        "resource": RESOURCE,
    }
    form.update(overrides)
    return client.post("/api/v1/oauth/token", data={k: v for k, v in form.items() if v is not None})


def tokens_for(
    client: TestClient, person: PrincipalRow, app_client: OAuthClient = CLAUDE
) -> dict[str, Any]:
    """The whole flow, ending with the app holding a token pair. The browser's cookies are
    cleared after, so later calls are the app's, not the person's."""
    connected = connect(client, person, app_client)
    response = exchange(client, connected, app_client)
    assert response.status_code == 200, response.text
    client.cookies.clear()
    body: dict[str, Any] = response.json()
    return body


def mcp(client: TestClient, token: str | None, method: str, params: dict[str, Any]) -> Any:
    headers = dict(JSON_RPC_HEADERS)
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        headers=headers,
    )


def call_tool(client: TestClient, token: str, name: str, arguments: dict[str, Any]) -> Any:
    return mcp(client, token, "tools/call", {"name": name, "arguments": arguments})


def last_record_event(services: ServiceBundle) -> tuple[str, str | None]:
    """The principal and agent label on the newest record-create audit row."""
    with services_db(services).read() as conn:
        row = conn.execute(
            text(
                "SELECT e.principal_id, l.label FROM audit_events e "
                "LEFT JOIN agent_labels l ON l.id = e.agent_label_id "
                "WHERE e.entity_type = 'record' AND e.action = 'create' ORDER BY e.id DESC"
            )
        ).first()
    assert row is not None
    return str(row[0]), row[1]


def services_db(services: ServiceBundle) -> Any:
    return services.principals._db


def _label_of(params: dict[str, str]) -> str:
    return CLAUDE.label if params.get("client_id") == CLAUDE.client_id else CHATGPT.label
