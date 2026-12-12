"""The OIDC authorization-code + PKCE flow (FR-I1, DD-10).

Distinct from `test_oidc.py`, which covers `OidcVerifier` (validating an ID token
already in hand); this covers `OidcFlowService`, which gets one: building the
authorization redirect and exchanging a code for it. The one network call — the
exchange — is made through an injected `httpx2.Client` over `httpx2.MockTransport`, so
nothing here listens on a socket, matching `test_oidc.py`'s own
network-free discipline for the verifier.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest

from glosswork.config import Settings
from glosswork.services.oidc import OidcNotConfiguredError
from glosswork.services.oidc_flow import OidcExchangeFailedError, OidcFlowService

ISSUER = "https://example.okta.com/oauth2/default"
CLIENT_ID = "0oa1glosswork"
REDIRECT_URI = "https://glosswork.example.com/api/v1/auth/oidc/callback"


def flow_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "auth_mode": "oidc",
        "oidc_issuer": ISSUER,
        "oidc_client_id": CLIENT_ID,
        "base_url": "https://glosswork.example.com",
        # These settings build real apps; none of these tests is about search,
        # so none should acquire a model dependency.
        "embedding_enabled": False,
    }
    base.update(overrides)
    return Settings(**base)


def okta_document(issuer: str = ISSUER) -> dict[str, str]:
    """Okta's discovery document, as the flow now reads its endpoints from it (change 61)."""
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/v1/authorize",
        "token_endpoint": f"{issuer}/v1/token",
        "jwks_uri": f"{issuer}/v1/keys",
    }


def mock_client(handler: Any = None, document: dict[str, str] | None = None) -> httpx2.Client:
    """A client whose transport serves the issuer's discovery document and hands every
    other request to ``handler``. Serving discovery is the one edit change 61 made to
    these tests; every assertion about the Okta URLs is as it was."""
    served = document if document is not None else okta_document()

    def routed(request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET" and request.url.path.endswith(
            "/.well-known/openid-configuration"
        ):
            return httpx2.Response(200, json=served)
        if handler is None:  # pragma: no cover - a test that expects no other call
            raise AssertionError(f"unexpected request to {request.url}")
        result: httpx2.Response = handler(request)
        return result

    return httpx2.Client(transport=httpx2.MockTransport(routed))


# ------------------------------------------------------------------------------ start


def test_start_builds_a_pkce_authorization_url() -> None:
    service = OidcFlowService(flow_settings(), mock_client())
    transaction = service.start(REDIRECT_URI)

    parsed = urlparse(transaction.authorization_url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "example.okta.com"
    assert parsed.path == "/oauth2/default/v1/authorize"
    params = parse_qs(parsed.query)
    assert params["response_type"] == ["code"]
    assert params["client_id"] == [CLIENT_ID]
    assert params["redirect_uri"] == [REDIRECT_URI]
    assert params["state"] == [transaction.state]
    assert params["code_challenge_method"] == ["S256"]
    assert "code_challenge" in params
    # PKCE: the challenge is derived from the verifier, not equal to it.
    assert params["code_challenge"][0] != transaction.code_verifier


def test_start_generates_fresh_state_and_verifier_each_call() -> None:
    service = OidcFlowService(flow_settings(), mock_client())
    first = service.start(REDIRECT_URI)
    second = service.start(REDIRECT_URI)
    assert first.state != second.state
    assert first.code_verifier != second.code_verifier


def test_start_refuses_in_standalone_mode() -> None:
    service = OidcFlowService(flow_settings(auth_mode="standalone"))
    with pytest.raises(OidcNotConfiguredError):
        service.start(REDIRECT_URI)


# --------------------------------------------------------------------- exchange_code


def test_exchange_code_posts_to_the_token_endpoint_and_returns_the_id_token() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["url"] = str(request.url)
        captured["body"] = dict(pair.split("=", 1) for pair in request.content.decode().split("&"))
        return httpx2.Response(200, json={"id_token": "the-id-token", "token_type": "Bearer"})

    service = OidcFlowService(flow_settings(), mock_client(handler))
    id_token = service.exchange_code("the-code", "the-verifier", REDIRECT_URI)

    assert id_token == "the-id-token"
    assert captured["url"] == f"{ISSUER}/v1/token"
    assert captured["body"]["grant_type"] == "authorization_code"
    assert captured["body"]["code"] == "the-code"
    assert captured["body"]["code_verifier"] == "the-verifier"
    assert captured["body"]["client_id"] == CLIENT_ID


def test_exchange_code_includes_the_client_secret_when_configured() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        body = dict(pair.split("=", 1) for pair in request.content.decode().split("&"))
        assert body["client_secret"] == "shh"
        return httpx2.Response(200, json={"id_token": "tok"})

    service = OidcFlowService(flow_settings(oidc_client_secret="shh"), mock_client(handler))
    service.exchange_code("code", "verifier", REDIRECT_URI)


def test_exchange_code_raises_when_the_provider_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(400, json={"error": "invalid_grant"})

    service = OidcFlowService(flow_settings(), mock_client(handler))
    with pytest.raises(OidcExchangeFailedError):
        service.exchange_code("bad-code", "verifier", REDIRECT_URI)


def test_exchange_code_raises_when_no_id_token_is_returned() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"access_token": "at", "token_type": "Bearer"})

    service = OidcFlowService(flow_settings(), mock_client(handler))
    with pytest.raises(OidcExchangeFailedError):
        service.exchange_code("code", "verifier", REDIRECT_URI)


def test_exchange_code_refuses_in_standalone_mode() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:  # pragma: no cover - must not run
        raise AssertionError("no network call should be attempted")

    service = OidcFlowService(flow_settings(auth_mode="standalone"), mock_client(handler))
    with pytest.raises(OidcNotConfiguredError):
        service.exchange_code("code", "verifier", REDIRECT_URI)


# ------------------------------------------------------------- discovery (change 61)

ENTRA_TENANT = "9f2c1d7e-0000-4000-8000-00000000e17a"
ENTRA_ISSUER = f"https://login.microsoftonline.com/{ENTRA_TENANT}/v2.0"


def entra_document() -> dict[str, str]:
    base = f"https://login.microsoftonline.com/{ENTRA_TENANT}/oauth2/v2.0"
    return {
        "issuer": ENTRA_ISSUER,
        "authorization_endpoint": f"{base}/authorize",
        "token_endpoint": f"{base}/token",
        "jwks_uri": f"https://login.microsoftonline.com/{ENTRA_TENANT}/discovery/v2.0/keys",
    }


def test_an_entra_issuer_signs_in_through_its_own_endpoints() -> None:
    """Entra's endpoints are under ``/oauth2/v2.0/``, not ``{issuer}/v1/``. Before change
    61 the flow appended Okta's suffixes and sent people to a page that does not exist."""
    posted: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        posted.append(str(request.url))
        return httpx2.Response(200, json={"id_token": "entra-id-token"})

    settings = flow_settings(oidc_issuer=ENTRA_ISSUER)
    service = OidcFlowService(settings, mock_client(handler, entra_document()))

    start = urlparse(service.start(REDIRECT_URI).authorization_url)
    assert start.netloc == "login.microsoftonline.com"
    assert start.path == f"/{ENTRA_TENANT}/oauth2/v2.0/authorize"
    assert service.exchange_code("code", "verifier", REDIRECT_URI) == "entra-id-token"
    assert posted == [f"https://login.microsoftonline.com/{ENTRA_TENANT}/oauth2/v2.0/token"]


def test_a_discovery_document_naming_another_issuer_is_refused() -> None:
    document = okta_document("https://attacker.example.com/oauth2/default")
    service = OidcFlowService(flow_settings(), mock_client(None, document))
    with pytest.raises(OidcNotConfiguredError, match="names the issuer"):
        service.start(REDIRECT_URI)


def test_a_plain_http_endpoint_is_refused_off_loopback() -> None:
    document = okta_document()
    document["token_endpoint"] = "http://example.okta.com/oauth2/default/v1/token"
    service = OidcFlowService(flow_settings(), mock_client(None, document))
    with pytest.raises(OidcNotConfiguredError, match="not an https address"):
        service.start(REDIRECT_URI)


def test_a_loopback_http_provider_is_accepted_for_the_test_suites() -> None:
    issuer = "http://localhost:9555"
    service = OidcFlowService(
        flow_settings(oidc_issuer=issuer), mock_client(None, okta_document(issuer))
    )
    assert service.start(REDIRECT_URI).authorization_url.startswith(f"{issuer}/v1/authorize?")


def test_an_unreadable_discovery_document_names_the_url() -> None:
    def broken(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, text="not here")

    client = httpx2.Client(transport=httpx2.MockTransport(broken))
    service = OidcFlowService(flow_settings(), client)
    with pytest.raises(OidcNotConfiguredError, match=r"\.well-known/openid-configuration"):
        service.start(REDIRECT_URI)


def test_discovery_is_read_once_per_process() -> None:
    reads: list[str] = []

    def counting(request: httpx2.Request) -> httpx2.Response:
        reads.append(request.method)
        return httpx2.Response(200, json=okta_document())

    service = OidcFlowService(
        flow_settings(), httpx2.Client(transport=httpx2.MockTransport(counting))
    )
    service.start(REDIRECT_URI)
    service.start(REDIRECT_URI)
    assert reads == ["GET"]
