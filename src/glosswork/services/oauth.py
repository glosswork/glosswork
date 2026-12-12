"""The workspace as its own OAuth authorization server for ``/mcp`` (change 61, FR-I20,
FR-I21).

Claude and ChatGPT connect each person by sign-in. An Owner adds the workspace's
``/mcp`` address as a connector with OAuth and types nothing else; each person clicks
Connect, signs in with whatever sign-in this workspace has, approves the app on a consent
screen, and is connected as themselves.

**Which apps.** Exactly two, pinned in :data:`OAUTH_CLIENTS`. Each is identified by its
Client ID Metadata Document URL (CIMD), which is the ``client_id`` both apps send when the
metadata advertises ``client_id_metadata_document_supported``, and each app's one redirect
address is pinned beside it. The workspace fetches nothing: a run-time fetch would make the
headline flow depend on ``claude.ai`` and ``chatgpt.com`` answering a server in a cloud
provider's range, and buy only that a changed redirect needs no release. Adding a client or
a redirect is a code change, reviewed.

**What a token is.** An access token is an ordinary ``access_tokens`` row (DD-8) with the
person's principal, ``role_scope`` of their role read inside the minting transaction, one
hour of life, the app's agent label and the grant it belongs to. ``PatTokenResolver``
verifies it with no new seam, so roles and grants apply exactly as for a session. A
refresh token is a row of ``oauth_refresh_tokens``. Both are stored as sha256 hashes.

**Single use.** Every spend is a conditional ``UPDATE`` whose row count decides: a pending
request is decided once, a code is exchanged once, and a refresh token rotates once.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlparse

from sqlalchemy import Connection

from glosswork.actor import ActorContext, anonymous_actor
from glosswork.auth import scope_allows
from glosswork.config import Settings
from glosswork.db import Database
from glosswork.errors import (
    ConflictError,
    InsufficientScopeError,
    NotFoundError,
    RateLimitedError,
)
from glosswork.repositories.interfaces import (
    AccessTokenRepository,
    AuditRepository,
    OAuthRepository,
    PrincipalRepository,
)
from glosswork.repositories.models import (
    AccessTokenRow,
    OAuthCodeRow,
    OAuthGrantRow,
    OAuthRefreshTokenRow,
    OAuthRequestRow,
    PrincipalRow,
)
from glosswork.services.base import make_event
from glosswork.services.oauth_grants import (
    OAUTH_CLIENTS,
    OAuthClient,
    client_for,
    revoke_grant_in_txn,
)
from glosswork.services.principals import role_scope
from glosswork.services.rate_limit import LoginRateLimiter
from glosswork.services.tokens import TOKEN_DISPLAY_PREFIX_CHARS, AccessTokenService, hash_token
from glosswork.timeutil import format_datetime, parse_datetime, utc_now

ACCESS_TOKEN_PREFIX = "gw_oat_"
REFRESH_TOKEN_PREFIX = "gw_ort_"
SECRET_CHARS = 43

# A pending request waits this long for the person's decision.
REQUEST_TTL_SECONDS = 600
# At most this many undecided requests exist at once; beyond it, authorize answers
# ``temporarily_unavailable``. The per-source limit below keeps one caller from filling it.
MAX_PENDING_REQUESTS = 1000
# Each source address may open this many requests per window, through the login limiter's
# own class (DD-18, F8 of the change plan).
AUTHORIZE_PER_SOURCE = 20
AUTHORIZE_WINDOW_SECONDS = 600
# A code is exchanged within this many seconds or never.
CODE_TTL_SECONDS = 60
# A refresh token rotated less than this long ago may be presented again and returns a new
# pair, revoking nothing: Claude refreshes on a 401 and on its own clock and waits 30 s for
# an answer, so a duplicate or a retry after a lost response is normal. Presented later
# than this, it revokes the whole grant (RFC 9700 section 4.14.2).
REFRESH_REUSE_GRACE_SECONDS = 60
# ``state`` is the client's opaque value, echoed back. Bounded like every input (DD-18).
MAX_STATE_LENGTH = 2048
CODE_CHALLENGE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43,128}$")
# The pending request id rides in the consent screen's path (P10 of the change plan).
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
REQUEST_BINDER_COOKIE = "gw_oauth_req"
REQUEST_BINDER_PATH = "/api/v1/oauth/requests"

PROTECTED_RESOURCE_PATH = "/.well-known/oauth-protected-resource"
AUTHORIZATION_SERVER_PATH = "/.well-known/oauth-authorization-server"
AUTHORIZE_PATH = "/api/v1/oauth/authorize"
TOKEN_PATH = "/api/v1/oauth/token"
CONSENT_PATH = "/workspace/connect"


# ----------------------------------------------------------------------- copy (C1 to C9)

C2_NO_CREDENTIAL = (
    "This workspace needs you to sign in. Add it as a connector with OAuth and click "
    "Connect, or send a personal access token as 'Authorization: Bearer gw_pat_...', made "
    "on the Setup page."
)
C4_UNKNOWN_APP = (
    "This workspace connects by sign-in only to Claude (claude.ai) and ChatGPT "
    "(chatgpt.com). The app that sent you here is neither. To connect another tool, make a "
    "personal access token on the Setup page."
)
C5_UNKNOWN_RETURN = (
    "The app asked to return to an address this workspace does not recognize, so the "
    "sign-in stopped here. Go back to the app and try Connect again."
)
C7_CODE = "This sign-in code was already used or has expired. Connect again from the app."
C7_REFRESH = "This connection was disconnected or has expired. Connect again from the app."
C7_MISMATCH = "The code does not match this app or its return address."
C7_PKCE = "The code verifier does not match."
C8_EXPIRED = "This connection request has expired. Go back to the app and click Connect again."

# Why a grant ended, written into its audit event's note and its row.
REASON_DISCONNECTED = "disconnected"
REASON_DISCONNECTED_BY_ADMIN = "disconnected by an administrator"
REASON_REFRESH_REUSED = "refresh token reused"
REASON_CODE_REUSED = "code reused"
REASON_DEACTIVATED = "person deactivated"
REASON_PASSWORD_RESET = "password reset"


class OAuthTokenError(Exception):
    """A token-endpoint refusal, answered as RFC 6749 section 5.2 JSON. Not a
    ``GlossworkError``: the clients reading it expect ``error`` and ``error_description``
    at the top level, not the product's envelope."""

    def __init__(self, error: str, description: str) -> None:
        super().__init__(description)
        self.error = error
        self.description = description


@dataclass(frozen=True, slots=True)
class AuthorizeErrorPage:
    """A refusal shown on the workspace's own page, because the redirect is not trusted."""

    message: str


@dataclass(frozen=True, slots=True)
class AuthorizeRedirect:
    """A refusal sent back to the app, carrying ``error``, ``state`` and ``iss``."""

    url: str


@dataclass(frozen=True, slots=True)
class AuthorizePending:
    """A stored request; the browser goes to the consent screen with this binder cookie."""

    request_id: str
    binder: str
    #: The app's label, so the sign-in page can say which app the person is connecting
    #: (C6) before they are signed in and can read the request itself.
    client_label: str


AuthorizeOutcome = AuthorizeErrorPage | AuthorizeRedirect | AuthorizePending


@dataclass(frozen=True, slots=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int


def s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii", errors="replace")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def is_oauth_access_token(token: str | None) -> bool:
    return bool(token) and str(token).startswith(ACCESS_TOKEN_PREFIX)


class OAuthService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        oauth_repo: OAuthRepository,
        token_repo: AccessTokenRepository,
        principal_repo: PrincipalRepository,
        audit_repo: AuditRepository,
        tokens: AccessTokenService,
    ) -> None:
        self._db = db
        self._settings = settings
        self._oauth = oauth_repo
        self._tokens = token_repo
        self._principals = principal_repo
        self._audit = audit_repo
        self._token_service = tokens
        self._authorize_limiter = LoginRateLimiter(
            AUTHORIZE_PER_SOURCE, AUTHORIZE_PER_SOURCE, AUTHORIZE_WINDOW_SECONDS
        )

    # ------------------------------------------------------------------ metadata

    @property
    def enabled(self) -> bool:
        return self._settings.oauth_enabled

    def issuer(self) -> str:
        """``GW_BASE_URL`` with no trailing slash: the metadata ``issuer`` and every
        ``iss`` parameter, byte for byte, from this one place. ChatGPT compares ``iss`` as
        an exact string."""
        return (self._settings.base_url or "").rstrip("/")

    def resource(self) -> str:
        return f"{self.issuer()}/mcp"

    def resource_metadata_url(self) -> str:
        return f"{self.issuer()}{PROTECTED_RESOURCE_PATH}/mcp"

    def protected_resource_metadata(self) -> dict[str, Any]:
        """RFC 9728. ``resource_name`` is the product's name, not the workspace's: no
        unauthenticated route reveals the workspace name."""
        return {
            "resource": self.resource(),
            "authorization_servers": [self.issuer()],
            "bearer_methods_supported": ["header"],
            "resource_name": "Glosswork",
        }

    def authorization_server_metadata(self) -> dict[str, Any]:
        """RFC 8414. CIMD advertised with public clients only, which is what makes Claude
        select its metadata document by default and ChatGPT prefer it."""
        issuer = self.issuer()
        return {
            "issuer": issuer,
            "authorization_endpoint": f"{issuer}{AUTHORIZE_PATH}",
            "token_endpoint": f"{issuer}{TOKEN_PATH}",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "client_id_metadata_document_supported": True,
            "authorization_response_iss_parameter_supported": True,
        }

    # ----------------------------------------------------------------- authorize

    def begin_authorization(
        self, params: Mapping[str, str], source_ip: str, now: datetime | None = None
    ) -> AuthorizeOutcome:
        """Validate an authorize request and store it for the person's decision.

        An unknown ``client_id`` or ``redirect_uri`` is answered on the workspace's own page
        and never redirected, because the redirect is not trusted yet. Every other refusal
        goes back to the app with ``error``, ``state`` and ``iss``.
        """
        client = client_for(params.get("client_id"))
        if client is None:
            return AuthorizeErrorPage(C4_UNKNOWN_APP)
        redirect_uri = params.get("redirect_uri")
        if redirect_uri != client.redirect_uri:
            return AuthorizeErrorPage(C5_UNKNOWN_RETURN)
        state = params.get("state") or ""

        def refuse(error: str, description: str) -> AuthorizeRedirect:
            return AuthorizeRedirect(
                self._redirect(
                    client.redirect_uri,
                    error=error,
                    error_description=description,
                    state=state or None,
                )
            )

        if params.get("response_type") != "code":
            return refuse("unsupported_response_type", "Only response_type=code is supported.")
        if not state or len(state) > MAX_STATE_LENGTH:
            return refuse(
                "invalid_request", f"state is required, at most {MAX_STATE_LENGTH} characters."
            )
        if params.get("code_challenge_method") != "S256":
            return refuse("invalid_request", "code_challenge_method must be S256.")
        challenge = params.get("code_challenge") or ""
        if not CODE_CHALLENGE_PATTERN.fullmatch(challenge):
            return refuse(
                "invalid_request", "code_challenge must be 43 to 128 base64url characters."
            )
        resource = params.get("resource")
        if resource is not None and not self._same_resource(resource):
            return refuse("invalid_target", f"This workspace's only resource is {self.resource()}.")
        try:
            self._authorize_limiter.check_and_record(
                "oauth-authorize", source_ip, attempt="connection request"
            )
        except RateLimitedError:
            return refuse(
                "temporarily_unavailable", "Too many connection requests. Try again shortly."
            )

        moment = now or utc_now()
        ts = format_datetime(moment)
        binder = secrets.token_urlsafe(32)
        request = OAuthRequestRow(
            id=secrets.token_urlsafe(32),
            binder_hash=hash_token(binder),
            client_id=client.client_id,
            redirect_uri=client.redirect_uri,
            code_challenge=challenge,
            resource=self.resource(),
            state=state,
            created_at=ts,
            expires_at=format_datetime(moment + timedelta(seconds=REQUEST_TTL_SECONDS)),
            decided_at=None,
        )
        with self._db.write() as conn:
            self._sweep(conn, ts)
            if self._oauth.count_live_requests(conn, ts) >= MAX_PENDING_REQUESTS:
                return refuse(
                    "temporarily_unavailable", "Too many connection requests. Try again shortly."
                )
            self._oauth.insert_request(conn, request)
        return AuthorizePending(request_id=request.id, binder=binder, client_label=client.label)

    def describe_request(
        self,
        actor: ActorContext,
        request_id: str,
        binder: str | None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """What the consent screen shows: the app, the person, the workspace."""
        self._require_session(actor, "Reading a connection request")
        ts = format_datetime(now or utc_now())
        with self._db.read() as conn:
            request = self._live_request(conn, request_id, binder, ts)
            client = client_for(request.client_id)
            person = self._principals.get(conn, actor.principal_id)
        assert client is not None and person is not None
        return {
            "request_id": request.id,
            "client": {"label": client.label, "name": client.name, "host": client.host},
            "principal": {
                "id": person.id,
                "display_name": person.display_name,
                "email": person.email,
            },
            "workspace_name": self._settings.workspace_name,
            "expires_at": request.expires_at,
        }

    def decide(
        self,
        actor: ActorContext,
        request_id: str,
        binder: str | None,
        *,
        approve: bool,
        principal_id: str,
        now: datetime | None = None,
    ) -> str:
        """Connect or Cancel. Returns the address the browser goes to next, the app's
        pinned redirect carrying a code or ``access_denied``, with ``state`` and ``iss``.

        ``principal_id`` is the person the screen showed; if the session now belongs to
        someone else (they switched account in another tab) the decision is refused.
        """
        self._require_session(actor, "Approving a connection")
        if principal_id != actor.principal_id:
            raise ConflictError(
                "You are now signed in as someone else than the person this screen showed. "
                "Reload the page and check who you are connecting as.",
                principal_id=principal_id,
            )
        moment = now or utc_now()
        ts = format_datetime(moment)
        with self._db.write() as conn:
            request = self._live_request(conn, request_id, binder, ts)
            if self._oauth.decide_request(conn, request.id, ts) != 1:
                raise ConflictError(C8_EXPIRED, reason="expired")
            client = client_for(request.client_id)
            assert client is not None
            if not approve:
                return self._redirect(
                    client.redirect_uri,
                    error="access_denied",
                    error_description="The person cancelled the connection.",
                    state=request.state,
                )
            person = self._principals.get(conn, actor.principal_id)
            if person is None or not person.is_active:
                raise ConflictError(C8_EXPIRED, reason="inactive")
            grant = OAuthGrantRow(
                id=str(uuid.uuid4()),
                principal_id=person.id,
                client_id=client.client_id,
                agent_label=client.label,
                resource=request.resource,
                created_at=ts,
                last_used_at=None,
                revoked_at=None,
                revoked_reason=None,
            )
            self._oauth.insert_grant(conn, grant)
            code = secrets.token_urlsafe(32)
            self._oauth.insert_code(
                conn,
                OAuthCodeRow(
                    code_hash=hash_token(code),
                    grant_id=grant.id,
                    principal_id=person.id,
                    client_id=client.client_id,
                    redirect_uri=client.redirect_uri,
                    code_challenge=request.code_challenge,
                    resource=request.resource,
                    expires_at=format_datetime(moment + timedelta(seconds=CODE_TTL_SECONDS)),
                    used_at=None,
                ),
            )
            self._audit.append(
                conn,
                [
                    make_event(
                        actor,
                        ts,
                        entity_type="oauth_grant",
                        entity_id=grant.id,
                        action="create",
                        new_value={"client": client.label, "principal_id": person.id},
                        note=f"connected {client.display_name}",
                    )
                ],
            )
        return self._redirect(client.redirect_uri, code=code, state=request.state)

    # --------------------------------------------------------------------- token

    def exchange(
        self, form: Mapping[str, str], request_id: str, now: datetime | None = None
    ) -> TokenPair:
        """The token endpoint: ``authorization_code`` or ``refresh_token``."""
        grant_type = form.get("grant_type")
        if grant_type == "authorization_code":
            return self._exchange_code(form, request_id, now or utc_now())
        if grant_type == "refresh_token":
            return self._refresh(form, request_id, now or utc_now())
        raise OAuthTokenError(
            "unsupported_grant_type", "grant_type must be authorization_code or refresh_token."
        )

    def _exchange_code(
        self, form: Mapping[str, str], request_id: str, moment: datetime
    ) -> TokenPair:
        code, client_id = form.get("code"), form.get("client_id")
        redirect_uri, verifier = form.get("redirect_uri"), form.get("code_verifier")
        if not code or not client_id or not redirect_uri or not verifier:
            raise OAuthTokenError(
                "invalid_request",
                "code, client_id, redirect_uri and code_verifier are all required.",
            )
        ts = format_datetime(moment)
        code_hash = hash_token(code)
        with self._db.read() as conn:
            row = self._oauth.get_code(conn, code_hash)
        if row is None or row.expires_at <= ts:
            raise OAuthTokenError("invalid_grant", C7_CODE)
        if row.used_at is not None:
            # RFC 6749 section 4.1.2: a code presented twice revokes what it issued.
            self._revoke_automatically(row.grant_id, REASON_CODE_REUSED, request_id, ts)
            raise OAuthTokenError("invalid_grant", C7_CODE)
        if client_id != row.client_id or redirect_uri != row.redirect_uri:
            raise OAuthTokenError("invalid_grant", C7_MISMATCH)
        if not hmac.compare_digest(s256(verifier), row.code_challenge):
            raise OAuthTokenError("invalid_grant", C7_PKCE)
        self._check_resource(form, row.resource)
        with self._db.write() as conn:
            if self._oauth.spend_code(conn, code_hash, ts) != 1:
                spent_by_another = True
            else:
                spent_by_another = False
                grant = self._oauth.get_grant(conn, row.grant_id)
                person = self._principals.get(conn, row.principal_id)
                if grant is None or grant.revoked_at is not None:
                    raise OAuthTokenError("invalid_grant", C7_CODE)
                if person is None or not person.is_active:
                    raise OAuthTokenError("invalid_grant", C7_CODE)
                return self._issue_pair(conn, grant, person, moment)
        if spent_by_another:
            # Lost a race with a concurrent exchange of the same code: that is a second use.
            self._revoke_automatically(row.grant_id, REASON_CODE_REUSED, request_id, ts)
        raise OAuthTokenError("invalid_grant", C7_CODE)

    def _refresh(self, form: Mapping[str, str], request_id: str, moment: datetime) -> TokenPair:
        presented, client_id = form.get("refresh_token"), form.get("client_id")
        if not presented or not client_id:
            raise OAuthTokenError("invalid_request", "refresh_token and client_id are required.")
        ts = format_datetime(moment)
        token_hash = hash_token(presented)
        with self._db.read() as conn:
            row = self._oauth.get_refresh_token(conn, token_hash)
            grant = None if row is None else self._oauth.get_grant(conn, row.grant_id)
        if row is None or grant is None or row.expires_at <= ts or grant.revoked_at is not None:
            raise OAuthTokenError("invalid_grant", C7_REFRESH)
        if client_id != grant.client_id:
            raise OAuthTokenError("invalid_grant", C7_MISMATCH)
        self._check_resource(form, grant.resource)
        if row.rotated_at is not None and not self._within_grace(row.rotated_at, moment):
            self._revoke_automatically(grant.id, REASON_REFRESH_REUSED, request_id, ts)
            raise OAuthTokenError("invalid_grant", C7_REFRESH)
        with self._db.write() as conn:
            # Read again inside the transaction: a disconnect or deactivation committed a
            # moment ago is honoured, and so is a demotion (the scope is read here).
            current = self._oauth.get_grant(conn, grant.id)
            person = self._principals.get(conn, grant.principal_id)
            if current is None or current.revoked_at is not None:
                raise OAuthTokenError("invalid_grant", C7_REFRESH)
            if person is None or not person.is_active:
                raise OAuthTokenError("invalid_grant", C7_REFRESH)
            # Rotation. A row count of 0 means another request rotated it a moment ago,
            # which is inside the grace by definition.
            self._oauth.rotate_refresh_token(conn, token_hash, ts)
            return self._issue_pair(conn, current, person, moment)

    def _issue_pair(
        self, conn: Connection, grant: OAuthGrantRow, person: PrincipalRow, moment: datetime
    ) -> TokenPair:
        """Mint one access token and one refresh token under ``grant``. No audit event:
        an hourly token is a transient credential under the grant, as an upload ticket is
        under its token, and one row per person per hour would bury the history."""
        ts = format_datetime(moment)
        access = ACCESS_TOKEN_PREFIX + secrets.token_urlsafe(48)[:SECRET_CHARS]
        refresh = REFRESH_TOKEN_PREFIX + secrets.token_urlsafe(48)[:SECRET_CHARS]
        client = client_for(grant.client_id)
        seconds = self._settings.oauth_access_token_seconds
        self._tokens.insert(
            conn,
            AccessTokenRow(
                id=str(uuid.uuid4()),
                principal_id=person.id,
                name=f"{client.display_name if client else grant.client_id} connection",
                token_hash=hash_token(access),
                token_prefix=access[:TOKEN_DISPLAY_PREFIX_CHARS],
                scope=role_scope(person.role),
                expires_at=format_datetime(moment + timedelta(seconds=seconds)),
                last_used_at=None,
                revoked_at=None,
                created_at=ts,
                created_by=person.id,
                agent_label=grant.agent_label,
                oauth_grant_id=grant.id,
            ),
        )
        self._oauth.insert_refresh_token(
            conn,
            OAuthRefreshTokenRow(
                token_hash=hash_token(refresh),
                grant_id=grant.id,
                issued_at=ts,
                expires_at=format_datetime(
                    moment + timedelta(days=self._settings.oauth_refresh_token_days)
                ),
                rotated_at=None,
            ),
        )
        self._oauth.touch_grant(conn, grant.id, ts)
        return TokenPair(access_token=access, refresh_token=refresh, expires_in=seconds)

    # -------------------------------------------------------------------- grants

    def list_grants(self, actor: ActorContext, *, everyone: bool = False) -> list[dict[str, Any]]:
        """Connected apps: the caller's own, or with ``everyone`` every person's, which
        is a delegation and goes through the one admin check (DD-12)."""
        with self._db.read() as conn:
            if everyone:
                self._token_service._require_admin_delegation(conn, actor, "Listing")
                grants = self._oauth.list_live_grants(conn)
            else:
                grants = self._oauth.list_live_grants(conn, actor.principal_id)
            people = {
                pid: self._principals.get(conn, pid) for pid in {g.principal_id for g in grants}
            }
        return [self._grant_doc(grant, people.get(grant.principal_id)) for grant in grants]

    def disconnect(
        self, actor: ActorContext, grant_id: str, now: datetime | None = None
    ) -> dict[str, Any]:
        """Revoke a grant and every access token minted under it, in one transaction
        (DD-22). Someone else's grant is the caller's to revoke only if they administer
        the workspace; otherwise it does not exist for them."""
        ts = format_datetime(now or utc_now())
        with self._db.write() as conn:
            grant = self._oauth.get_grant(conn, grant_id)
            if grant is None:
                raise NotFoundError("app connection", grant_id)
            reason = REASON_DISCONNECTED
            if grant.principal_id != actor.principal_id:
                caller = self._principals.get(conn, actor.principal_id)
                is_admin = caller is not None and caller.role == "admin"
                if not (is_admin and scope_allows(actor.scope, "admin")):
                    raise NotFoundError("app connection", grant_id)
                reason = REASON_DISCONNECTED_BY_ADMIN
            self._audit.append(
                conn, revoke_grant_in_txn(conn, self._oauth, self._tokens, actor, grant, ts, reason)
            )
            person = self._principals.get(conn, grant.principal_id)
            refreshed = self._oauth.get_grant(conn, grant_id)
        assert refreshed is not None
        return self._grant_doc(refreshed, person)

    # ------------------------------------------------------------------- helpers

    def _revoke_automatically(self, grant_id: str, reason: str, request_id: str, ts: str) -> None:
        """A revocation the workspace makes itself (a reused code or refresh token),
        attributed to the deployment's own account rather than to the person."""
        actor = anonymous_actor(request_id)
        with self._db.write() as conn:
            grant = self._oauth.get_grant(conn, grant_id)
            if grant is None or grant.revoked_at is not None:
                return
            self._audit.append(
                conn, revoke_grant_in_txn(conn, self._oauth, self._tokens, actor, grant, ts, reason)
            )

    def _live_request(
        self, conn: Connection, request_id: str, binder: str | None, ts: str
    ) -> OAuthRequestRow:
        request = (
            self._oauth.get_request(conn, request_id)
            if REQUEST_ID_PATTERN.fullmatch(request_id)
            else None
        )
        if (
            request is None
            or not binder
            or not hmac.compare_digest(request.binder_hash, hash_token(binder))
            or request.decided_at is not None
            or request.expires_at <= ts
        ):
            raise ConflictError(C8_EXPIRED, reason="expired")
        return request

    def _same_resource(self, resource: str) -> bool:
        """``resource`` names this workspace's ``/mcp``: the host compared without case
        and one trailing slash ignored, everything else exact."""
        candidate = urlparse(resource[:-1] if resource.endswith("/") else resource)
        expected = urlparse(self.resource())
        return (
            candidate.scheme == expected.scheme
            and (candidate.netloc or "").lower() == expected.netloc.lower()
            and candidate.path == expected.path
            and not candidate.query
            and not candidate.fragment
        )

    def _check_resource(self, form: Mapping[str, str], bound: str) -> None:
        resource = form.get("resource")
        if resource is not None and not (
            self._same_resource(resource) and bound == self.resource()
        ):
            raise OAuthTokenError(
                "invalid_target", f"This workspace's only resource is {self.resource()}."
            )

    @staticmethod
    def _within_grace(rotated_at: str, moment: datetime) -> bool:
        try:
            rotated = parse_datetime(rotated_at)
        except ValueError:
            return False
        return moment - rotated < timedelta(seconds=REFRESH_REUSE_GRACE_SECONDS)

    def _redirect(self, redirect_uri: str, **params: str | None) -> str:
        """The app's pinned redirect with ``params`` and ``iss``, in that order."""
        query = {key: value for key, value in params.items() if value is not None}
        query["iss"] = self.issuer()
        return f"{redirect_uri}?{urlencode(query)}"

    def _sweep(self, conn: Connection, ts: str) -> None:
        """Expired requests, codes, refresh tokens and OAuth access tokens are deleted
        here, as a request is opened, the way expired sign-in codes are deleted as a code
        is written: no timer."""
        self._oauth.sweep(conn, ts)
        self._tokens.delete_expired_oauth_tokens(conn, ts)

    @staticmethod
    def _require_session(actor: ActorContext, operation: str) -> None:
        if actor.auth_method != "session":
            raise InsufficientScopeError.for_session_only(
                operation,
                actor.auth_method,
                actor.scope,
                why="an agent cannot approve a connection for itself.",
            )

    @staticmethod
    def _grant_doc(grant: OAuthGrantRow, person: PrincipalRow | None) -> dict[str, Any]:
        client = client_for(grant.client_id)
        return {
            "id": grant.id,
            "client": {
                "label": grant.agent_label,
                "name": client.name if client else grant.client_id,
                "host": client.host if client else urlparse(grant.client_id).netloc,
            },
            "principal": {
                "id": grant.principal_id,
                "display_name": person.display_name if person else None,
                "email": person.email if person else None,
            },
            "created_at": grant.created_at,
            "last_used_at": grant.last_used_at,
            "revoked_at": grant.revoked_at,
        }


__all__ = [
    "ACCESS_TOKEN_PREFIX",
    "OAUTH_CLIENTS",
    "REFRESH_REUSE_GRACE_SECONDS",
    "REFRESH_TOKEN_PREFIX",
    "AuthorizeErrorPage",
    "AuthorizePending",
    "AuthorizeRedirect",
    "OAuthClient",
    "OAuthService",
    "OAuthTokenError",
    "TokenPair",
    "client_for",
    "is_oauth_access_token",
    "revoke_grant_in_txn",
]
