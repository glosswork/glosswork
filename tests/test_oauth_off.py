"""AC8 of change 61, a fence: with ``GW_OAUTH_ENABLED`` unset, every new path answers what
it answered before the change (Q73). These assertions cannot fail on the tree before the
change, by construction; they hold the line for the trees after it.

The app is built with a stand-in frontend so the SPA fallback is live, which is what a
deployment serves: without it a well-known path would 404 whether or not a route existed.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import glosswork.app as app_module
from glosswork.app import create_app
from glosswork.config import ConfigError, Settings, check_oauth
from tests.conftest import auth, mint_scope_tokens

INDEX_HTML = "<!doctype html><html><body><div id=root></div></body></html>"
BASE = "http://localhost"


@pytest.fixture
def off_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(INDEX_HTML)
    monkeypatch.setattr(app_module, "FRONTEND_DIST_DIR", dist)
    return create_app(
        Settings(
            data_dir=tmp_path / "data", embedding_enabled=False, base_url=BASE, cookie_secure=False
        )
    )


@pytest.fixture
def client(off_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(off_app, base_url=BASE, follow_redirects=False) as test_client:
        yield test_client


@pytest.mark.parametrize(
    "path",
    [
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-authorization-server",
        "/workspace/connect/abc",
    ],
)
def test_the_well_known_paths_and_the_consent_screen_are_the_spa(
    client: TestClient, path: str
) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.text == INDEX_HTML
    assert "x-frame-options" not in response.headers


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("GET", "/api/v1/oauth/authorize", 404),
        # A POST meets the SPA fallback's GET route and is refused for its method, exactly
        # as any unknown POST under /api/ is.
        ("POST", "/api/v1/oauth/token", 405),
        ("GET", "/api/v1/oauth/requests/abc", 404),
        ("GET", "/api/v1/oauth/grants", 404),
    ],
)
def test_the_oauth_api_paths_do_not_exist(
    client: TestClient, off_app: FastAPI, method: str, path: str, status: int
) -> None:
    token = mint_scope_tokens(off_app.state.services)["admin"]
    response = client.request(method, path, headers=auth(token))
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/json")


def test_mcp_without_a_credential_answers_todays_json_rpc_error(client: TestClient) -> None:
    response = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={"Accept": "application/json, text/event-stream"},
    )
    assert response.status_code == 200
    assert "www-authenticate" not in response.headers
    assert "carried no credential" in response.json()["error"]["message"]


def test_oidc_start_stores_no_return_path(tmp_path: Path) -> None:
    import httpx2

    issuer = "https://example.okta.com/oauth2/default"

    def discovery(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "issuer": issuer,
                "authorization_endpoint": f"{issuer}/v1/authorize",
                "token_endpoint": f"{issuer}/v1/token",
            },
        )

    settings = Settings(
        data_dir=tmp_path / "data",
        embedding_enabled=False,
        auth_mode="oidc",
        oidc_issuer=issuer,
        oidc_client_id="client",
        base_url="https://glosswork.example.com",
    )
    http = httpx2.Client(transport=httpx2.MockTransport(discovery))
    with TestClient(create_app(settings, oidc_http_client=http), follow_redirects=False) as c:
        response = c.get("/api/v1/auth/oidc/start", params={"return_to": "/workspace/connect/x"})
    cookie = next(h for h in response.headers.get_list("set-cookie") if h.startswith("gw_oidc_tx="))
    value = cookie.split(";", 1)[0].split("=", 1)[1]
    assert value.count(":") == 1
    assert "/workspace/connect" not in cookie


@pytest.mark.parametrize(
    "base_url",
    [None, "http://tracker.example.com", "ftp://localhost", "https://x.example.com/?a=1"],
)
def test_turning_it_on_needs_an_https_base_url(tmp_path: Path, base_url: str | None) -> None:
    settings = Settings(data_dir=tmp_path, oauth_enabled=True, base_url=base_url)
    with pytest.raises(ConfigError, match="GW_BASE_URL"):
        check_oauth(settings)


@pytest.mark.parametrize(
    "base_url", ["https://tracker.example.com", "http://localhost:8000", "http://127.0.0.1"]
)
def test_an_https_or_loopback_base_url_is_accepted(tmp_path: Path, base_url: str) -> None:
    check_oauth(Settings(data_dir=tmp_path, oauth_enabled=True, base_url=base_url))
