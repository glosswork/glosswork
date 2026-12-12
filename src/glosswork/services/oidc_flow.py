"""OIDC authorization-code + PKCE flow (FR-I1, DD-10).

Distinct from ``services/oidc.py``'s ``OidcVerifier``, which validates an ID token
once one is in hand; this module is what gets one: it builds the authorization
redirect and exchanges the code the provider returns for an ID token.

The authorization and token endpoints are read from the issuer's
``.well-known/openid-configuration`` (change 61), so a provider with any endpoint layout
works: Okta's ``{issuer}/v1/authorize`` and Microsoft Entra ID's
``.../oauth2/v2.0/authorize`` alike. Before change 61 this module appended Okta's two
suffixes to the issuer, which is why Entra could not sign anyone in. The document's
``issuer`` must equal the configured issuer exactly, and both endpoints must be ``https``
(plain ``http`` only on a loopback host, for the test suite's fake provider). The two
values are cached for the life of the process and fetched once more when an exchange
fails, in case the provider moved them.

Every network call this module makes goes through an injected ``httpx2.Client`` -- the
same DD-8-shaped seam ``JwksSource`` uses for the verifier -- so the test suite verifies
it against ``httpx2.MockTransport`` with nothing listening on a socket.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import threading
from dataclasses import dataclass
from urllib.parse import urlencode, urlparse

import httpx2

from glosswork.config import Settings
from glosswork.services.oidc import OidcNotConfiguredError

DISCOVERY_PATH = "/.well-known/openid-configuration"
# Plain ``http`` endpoints are refused except on these hosts, where nothing outside the
# machine can reach them: the e2e suite's fake provider listens on one.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

# 32 random bytes -> a 43-character base64url token, within RFC 7636's 43-128 range.
CODE_VERIFIER_BYTES = 32
STATE_BYTES = 32

OIDC_SCOPES = "openid profile email"


def _code_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass(frozen=True, slots=True)
class OidcEndpoints:
    """The two endpoints the flow needs, as the issuer's discovery document names them."""

    authorization_endpoint: str
    token_endpoint: str


class OidcExchangeFailedError(OidcNotConfiguredError):
    """The provider's token endpoint refused the code, or answered with no
    ``id_token``. Distinct from :class:`~glosswork.services.oidc.InvalidIdTokenError`,
    which is raised once an ID token is in hand and fails *verification*; this is
    raised before one exists at all."""


@dataclass(frozen=True, slots=True)
class OidcTransaction:
    """What ``start`` hands the caller: the URL to redirect the browser to, and the
    two secrets that must survive round-trip to the callback in ``gw_oidc_tx``
    (DD-10) so ``finish`` can validate ``state`` and complete PKCE."""

    authorization_url: str
    state: str
    code_verifier: str


class OidcFlowService:
    def __init__(self, settings: Settings, http_client: httpx2.Client | None = None) -> None:
        self._settings = settings
        self._http = http_client or httpx2.Client(timeout=10.0)
        self._endpoints: OidcEndpoints | None = None
        self._lock = threading.Lock()

    def start(self, redirect_uri: str) -> OidcTransaction:
        """Build the authorization redirect (FR-I1): a fresh ``state`` and PKCE
        ``code_verifier``/``code_challenge`` pair, generated with ``secrets`` and
        ``hashlib`` exactly as DD-9's session identifiers are."""
        _issuer, client_id = self._require_configured()
        state = secrets.token_urlsafe(STATE_BYTES)
        code_verifier = secrets.token_urlsafe(CODE_VERIFIER_BYTES)
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": OIDC_SCOPES,
            "state": state,
            "code_challenge": _code_challenge(code_verifier),
            "code_challenge_method": "S256",
        }
        endpoint = self.endpoints().authorization_endpoint
        separator = "&" if urlparse(endpoint).query else "?"
        url = f"{endpoint}{separator}{urlencode(params)}"
        return OidcTransaction(authorization_url=url, state=state, code_verifier=code_verifier)

    def exchange_code(self, code: str, code_verifier: str, redirect_uri: str) -> str:
        """Trade the authorization code for an ID token. Called only after the
        callback route has already compared ``state``: a mismatched or missing state is
        refused before the code is exchanged."""
        _issuer, client_id = self._require_configured()
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": code_verifier,
        }
        if self._settings.oidc_client_secret:
            data["client_secret"] = self._settings.oidc_client_secret
        cached = self.endpoints().token_endpoint
        response = self._http.post(cached, data=data)
        if response.status_code != 200:
            # Discovery is read once more, in case the provider moved its token endpoint
            # since this process cached it, and the code is sent again only if it did: the
            # code is still unspent when the endpoint itself was wrong, which is the only
            # case a second attempt can rescue.
            fresh = self.endpoints(refresh=True).token_endpoint
            if fresh != cached:
                response = self._http.post(fresh, data=data)
        if response.status_code != 200:
            raise OidcExchangeFailedError(
                "The identity provider refused to exchange the authorization code for "
                "a token. Sign in again; if this repeats, check GW_OIDC_CLIENT_SECRET."
            )
        body = response.json()
        id_token = body.get("id_token")
        if not id_token:
            raise OidcExchangeFailedError(
                "The identity provider's token response carried no 'id_token'. Check "
                "that the OIDC scope includes 'openid'."
            )
        return str(id_token)

    def _require_configured(self) -> tuple[str, str]:
        if self._settings.auth_mode == "standalone":
            raise OidcNotConfiguredError(
                "This deployment runs in 'standalone' mode and does not accept OIDC "
                "identities. Set GW_AUTH_MODE to 'oidc' or 'both' to enable them."
            )
        issuer = self._settings.oidc_issuer
        client_id = self._settings.oidc_client_id
        if not issuer or not client_id:
            raise OidcNotConfiguredError(
                "OIDC is enabled but GW_OIDC_ISSUER and GW_OIDC_CLIENT_ID are not both set."
            )
        return issuer, client_id

    def endpoints(self, *, refresh: bool = False) -> OidcEndpoints:
        """The issuer's authorization and token endpoints, from its discovery document.

        Cached for the process. A failure names the URL it read, because the fix is
        almost always the issuer value: Entra's is
        ``https://login.microsoftonline.com/<tenant id>/v2.0``, and Okta's ends at the
        authorization server (``.../oauth2/default``).
        """
        issuer, _client_id = self._require_configured()
        with self._lock:
            if self._endpoints is not None and not refresh:
                return self._endpoints
            url = issuer.rstrip("/") + DISCOVERY_PATH
            try:
                response = self._http.get(url)
                document = response.json() if response.status_code == 200 else None
            except (httpx2.HTTPError, ValueError) as exc:
                raise OidcNotConfiguredError(
                    f"The identity provider's OpenID configuration at {url} could not be "
                    f"read ({type(exc).__name__}). Check GW_OIDC_ISSUER."
                ) from exc
            if not isinstance(document, dict):
                raise OidcNotConfiguredError(
                    f"The identity provider's OpenID configuration at {url} did not answer "
                    "with a JSON document. Check GW_OIDC_ISSUER."
                )
            if document.get("issuer") != issuer:
                raise OidcNotConfiguredError(
                    f"The OpenID configuration at {url} names the issuer "
                    f"{document.get('issuer')!r}, not {issuer!r}. Set GW_OIDC_ISSUER to the "
                    "exact issuer value the provider publishes."
                )
            endpoints = OidcEndpoints(
                authorization_endpoint=_endpoint(document, "authorization_endpoint", url),
                token_endpoint=_endpoint(document, "token_endpoint", url),
            )
            self._endpoints = endpoints
            return endpoints


def _endpoint(document: dict[str, object], name: str, url: str) -> str:
    value = document.get(name)
    if not isinstance(value, str) or not value:
        raise OidcNotConfiguredError(
            f"The OpenID configuration at {url} declares no {name!r}, so sign-in cannot start."
        )
    parsed = urlparse(value)
    secure = parsed.scheme == "https" or (
        parsed.scheme == "http" and (parsed.hostname or "") in LOOPBACK_HOSTS
    )
    if not secure or not parsed.netloc:
        raise OidcNotConfiguredError(
            f"The OpenID configuration at {url} declares {name} {value!r}, which is not an "
            "https address. Sign-in sends a code over it, so it must be https."
        )
    return value
