"""AC2 of change 61: the metadata Claude and ChatGPT read, and the ``401`` that starts
sign-in on ``/mcp``, which a pasted ``gw_pat_`` never meets."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from glosswork.middleware import OAUTH_ACCESS_TOKEN_PREFIX
from glosswork.services.oauth import ACCESS_TOKEN_PREFIX
from tests.conftest import make_actor, mint_scope_tokens
from tests.oauth_support import BASE, browser, make_person, mcp, oauth_app, services_of, tokens_for

RESOURCE_METADATA = f'Bearer resource_metadata="{BASE}/.well-known/oauth-protected-resource/mcp"'


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    return oauth_app(tmp_path / "data")


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with browser(app) as test_client:
        yield test_client


def test_protected_resource_metadata(client: TestClient) -> None:
    for path in (
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-protected-resource",
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert response.json() == {
            "resource": f"{BASE}/mcp",
            "authorization_servers": [BASE],
            "bearer_methods_supported": ["header"],
            "resource_name": "Glosswork",
        }


def test_authorization_server_metadata(client: TestClient) -> None:
    response = client.get("/.well-known/oauth-authorization-server")
    assert response.status_code == 200
    assert response.json() == {
        "issuer": BASE,
        "authorization_endpoint": f"{BASE}/api/v1/oauth/authorize",
        "token_endpoint": f"{BASE}/api/v1/oauth/token",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
    }


def test_the_issuer_has_no_trailing_slash_even_when_the_setting_does(tmp_path: Path) -> None:
    with browser(oauth_app(tmp_path / "data", base_url=f"{BASE}/")) as client:
        assert client.get("/.well-known/oauth-authorization-server").json()["issuer"] == BASE


def test_mcp_with_no_credential_answers_401_with_the_resource_metadata(client: TestClient) -> None:
    response = mcp(client, None, "initialize", {})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == RESOURCE_METADATA
    body = response.json()
    assert body["error"] == "invalid_token"
    assert body["error_description"].startswith("This workspace needs you to sign in.")


def test_a_refused_oauth_token_answers_401_with_invalid_token(
    app: FastAPI, client: TestClient
) -> None:
    person = make_person(services_of(app))
    pair = tokens_for(client, person)
    services_of(app).principals.deactivate_principal(make_actor(), person.id)
    response = mcp(client, pair["access_token"], "tools/list", {})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == f'{RESOURCE_METADATA}, error="invalid_token"'


def test_an_unknown_oauth_shaped_token_answers_401(client: TestClient) -> None:
    response = mcp(client, ACCESS_TOKEN_PREFIX + "x" * 43, "tools/list", {})
    assert response.status_code == 401
    assert 'error="invalid_token"' in response.headers["www-authenticate"]


@pytest.mark.parametrize("authorization", ["Bearer gw_pat_wrong", "Bearer ", ""])
def test_a_wrong_pasted_token_keeps_todays_json_rpc_answer(
    client: TestClient, authorization: str
) -> None:
    """The Desktop extension's promise: a wrong pasted token never meets a ``401``, so its
    proxy never opens a browser."""
    response = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={"Accept": "application/json, text/event-stream", "Authorization": authorization},
    )
    assert response.status_code == 200
    assert "www-authenticate" not in response.headers
    assert response.json()["error"]["code"] == -32600


def test_a_valid_pat_still_works_on_mcp_with_oauth_on(app: FastAPI, client: TestClient) -> None:
    token = mint_scope_tokens(services_of(app))["read"]
    response = mcp(client, token, "tools/list", {})
    assert response.status_code == 200
    assert "result" in response.json()


def test_the_two_spellings_of_the_access_token_prefix_agree() -> None:
    """``middleware`` may not import the service layer, so it spells the prefix itself."""
    assert OAUTH_ACCESS_TOKEN_PREFIX == ACCESS_TOKEN_PREFIX
