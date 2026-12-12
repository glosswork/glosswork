"""The two apps this workspace connects by sign-in, and the one way a connection ends
(change 61).

Separate from ``services/oauth.py`` so ``services/principals.py`` can revoke a person's
connections on deactivation or a password reset, in its own transaction, without importing
the authorization server (which imports ``role_scope`` from it).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection

from glosswork.actor import ActorContext
from glosswork.repositories.interfaces import AccessTokenRepository, OAuthRepository
from glosswork.repositories.models import OAuthGrantRow
from glosswork.services.base import make_event


@dataclass(frozen=True, slots=True)
class OAuthClient:
    """One app this workspace connects by sign-in."""

    client_id: str
    redirect_uri: str
    label: str
    name: str
    host: str

    @property
    def display_name(self) -> str:
        return f"{self.name} ({self.host})"


# The two clients (change 61, "The two clients"). Each row is what the app's own metadata
# document said on 2026-12-11. ``client_id`` and ``redirect_uri`` are compared as exact
# strings: no case folding, no trailing slash.
OAUTH_CLIENTS: tuple[OAuthClient, ...] = (
    OAuthClient(
        client_id="https://claude.ai/oauth/mcp-oauth-client-metadata",
        redirect_uri="https://claude.ai/api/mcp/auth_callback",
        label="claude",
        name="Claude",
        host="claude.ai",
    ),
    OAuthClient(
        client_id="https://chatgpt.com/oauth/client.json",
        redirect_uri="https://chatgpt.com/connector_platform_oauth_redirect",
        label="chatgpt",
        name="ChatGPT",
        host="chatgpt.com",
    ),
)
_CLIENTS_BY_ID = {client.client_id: client for client in OAUTH_CLIENTS}


def client_for(client_id: str | None) -> OAuthClient | None:
    """The pinned client with exactly this id, or ``None``."""
    return _CLIENTS_BY_ID.get(client_id or "")


def revoke_grant_in_txn(
    conn: Connection,
    oauth_repo: OAuthRepository,
    token_repo: AccessTokenRepository,
    actor: ActorContext,
    grant: OAuthGrantRow,
    ts: str,
    reason: str,
) -> list[Any]:
    """Revoke one grant and every live access token under it, on the caller's
    transaction, and return the one audit event that records it. The tokens get no event
    of their own: the grant is what a person connected and what an administrator reads."""
    if oauth_repo.revoke_grant(conn, grant.id, ts, reason) != 1:
        return []
    for token in token_repo.list_live_for_grant(conn, grant.id, ts):
        token_repo.update_row(conn, token.id, {"revoked_at": ts})
    client = client_for(grant.client_id)
    name = client.display_name if client else grant.client_id
    return [
        make_event(
            actor,
            ts,
            entity_type="oauth_grant",
            entity_id=grant.id,
            action="revoke",
            field_key="revoked_at",
            old_value=None,
            new_value=ts,
            note=f"{reason}: {name}",
        )
    ]
