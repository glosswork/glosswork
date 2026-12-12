"""AC5 of change 61: exactly the two pinned apps are accepted, each only with its pinned
return address, and the authorize path fetches nothing."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from glosswork.services.oauth_grants import OAUTH_CLIENTS
from tests.oauth_support import CHATGPT, CLAUDE, authorize_params, browser, oauth_app, start

C4_START = "This workspace connects by sign-in only to Claude (claude.ai) and ChatGPT"


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    return oauth_app(tmp_path / "data")


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with browser(app) as test_client:
        yield test_client


def test_the_pinned_table_is_exactly_the_two_documents() -> None:
    assert [(c.client_id, c.redirect_uri, c.label) for c in OAUTH_CLIENTS] == [
        (
            "https://claude.ai/oauth/mcp-oauth-client-metadata",
            "https://claude.ai/api/mcp/auth_callback",
            "claude",
        ),
        (
            "https://chatgpt.com/oauth/client.json",
            "https://chatgpt.com/connector_platform_oauth_redirect",
            "chatgpt",
        ),
    ]


@pytest.mark.parametrize("app_client", [CLAUDE, CHATGPT], ids=["claude", "chatgpt"])
def test_each_pinned_app_is_accepted_with_its_own_return_address(
    client: TestClient, app_client: object
) -> None:
    start(client, authorize_params(app_client))  # type: ignore[arg-type]


def test_an_app_is_refused_with_the_other_apps_return_address(client: TestClient) -> None:
    response = client.get(
        "/api/v1/oauth/authorize",
        params=authorize_params(CLAUDE, redirect_uri=CHATGPT.redirect_uri),
    )
    assert response.status_code == 400
    assert "location" not in response.headers


@pytest.mark.parametrize(
    "client_id",
    [
        "https://chatgpt.com/oauth/abc123/client.json",  # the callback-ID form
        "https://claude.ai/oauth/mcp-oauth-client-metadata/confidential_client",
        "https://claude.ai/oauth/claude-code-client-metadata",  # Claude Code's document
        "https://CLAUDE.ai/oauth/mcp-oauth-client-metadata",
        "https://claude.ai/oauth/mcp-oauth-client-metadata/",
        "",
    ],
)
def test_every_other_client_id_is_refused_with_c4(client: TestClient, client_id: str) -> None:
    response = client.get("/api/v1/oauth/authorize", params=authorize_params(client_id=client_id))
    assert response.status_code == 400
    assert "location" not in response.headers
    assert C4_START in response.text


def test_the_authorize_path_makes_no_outbound_request(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No client document is fetched. Any HTTP request made through ``httpx2`` raises."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the authorize path made an outbound request")

    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", refuse)
    monkeypatch.setattr("urllib.request.urlopen", refuse)
    start(client, authorize_params(CLAUDE))
    start(client, authorize_params(CHATGPT))
