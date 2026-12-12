"""The OAuth authorization server's routes (change 61). Thin adapters over
``OAuthService`` (DD-3); registered only when ``GW_OAUTH_ENABLED`` is true, so with it
unset none of these paths exists and each answers exactly as before.

- ``/.well-known/oauth-protected-resource[/mcp]`` and
  ``/.well-known/oauth-authorization-server``: the metadata Claude and ChatGPT read.
  Server paths, outside ``/api/``, so the edge resolves no credential on them.
- ``GET /api/v1/oauth/authorize`` and ``POST /api/v1/oauth/token``: credential-exempt
  (``middleware.AUTH_PUBLIC_PATHS``, ``scopes.SCOPE_EXEMPT_PATHS``), because the app
  calling them has no credential yet, by design.
- ``/api/v1/oauth/requests/{id}`` and its decision: what the consent screen reads and
  posts. A browser session only, refused to any bearer token in the service, so no agent
  can approve a connection for itself.
- ``/api/v1/oauth/grants``: Connected apps on the Setup page.

None of these waits on the search model: nothing here searches.
"""

from __future__ import annotations

import html
from typing import Annotated, Any
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from glosswork.actor import ActorContext
from glosswork.api_deps import (
    StrictBody,
    get_actor,
    get_request_id,
    get_services,
    get_settings,
    raw_body,
    source_ip,
)
from glosswork.config import Settings
from glosswork.cookies import cookie_kwargs
from glosswork.scopes import require_scope
from glosswork.services import ServiceBundle
from glosswork.services.oauth import (
    AUTHORIZATION_SERVER_PATH,
    CONSENT_PATH,
    PROTECTED_RESOURCE_PATH,
    REQUEST_BINDER_COOKIE,
    REQUEST_BINDER_PATH,
    REQUEST_TTL_SECONDS,
    AuthorizeErrorPage,
    AuthorizeRedirect,
    OAuthTokenError,
)

router = APIRouter(tags=["oauth"])

ActorDep = Annotated[ActorContext, Depends(get_actor)]
ServicesDep = Annotated[ServiceBundle, Depends(get_services)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
RequestIdDep = Annotated[str, Depends(get_request_id)]

FORM_CONTENT_TYPE = "application/x-www-form-urlencoded"
# RFC 6749 section 5.1: a token response is never cached.
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


class DecisionBody(StrictBody):
    approve: bool
    # The person the consent screen showed. Refused if the session now belongs to someone
    # else, so switching account in another tab cannot connect the wrong person.
    principal_id: str


# ---------------------------------------------------------------------------- metadata


@router.get(f"{PROTECTED_RESOURCE_PATH}/mcp", include_in_schema=False)
@router.get(PROTECTED_RESOURCE_PATH, include_in_schema=False)
def protected_resource_metadata(services: ServicesDep) -> dict[str, Any]:
    return services.oauth.protected_resource_metadata()


@router.get(AUTHORIZATION_SERVER_PATH, include_in_schema=False)
def authorization_server_metadata(services: ServicesDep) -> dict[str, Any]:
    return services.oauth.authorization_server_metadata()


# --------------------------------------------------------------------------- authorize


def _error_page(message: str) -> HTMLResponse:
    """The workspace's own page for a request whose return address is not trusted (C4,
    C5). Plain HTML, because the app never gets control back."""
    body = (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Cannot connect</title></head><body style='font-family: system-ui, sans-serif;"
        " max-width: 36rem; margin: 4rem auto; padding: 0 1rem; line-height: 1.5'>"
        f"<h1>Cannot connect</h1><p>{html.escape(message)}</p></body></html>"
    )
    return HTMLResponse(body, status_code=400)


@router.get("/api/v1/oauth/authorize")
def authorize(request: Request, settings: SettingsDep, services: ServicesDep) -> Response:
    """Validate the request, store it, and send the browser to the consent screen, which
    signs the person in on the way if they are not signed in yet."""
    params = dict(request.query_params)
    outcome = services.oauth.begin_authorization(params, source_ip(request))
    if isinstance(outcome, AuthorizeErrorPage):
        return _error_page(outcome.message)
    if isinstance(outcome, AuthorizeRedirect):
        return RedirectResponse(outcome.url, status_code=302)
    # ``app`` is for the sign-in page's C6 line only. It grants nothing: the consent screen
    # reads the app from the stored request.
    response = RedirectResponse(
        f"{CONSENT_PATH}/{outcome.request_id}?app={outcome.client_label}", status_code=302
    )
    response.set_cookie(
        REQUEST_BINDER_COOKIE,
        outcome.binder,
        max_age=REQUEST_TTL_SECONDS,
        **cookie_kwargs(settings, http_only=True, path=REQUEST_BINDER_PATH),
    )
    return response


# ------------------------------------------------------------------------------- token


def _token_error(exc: OAuthTokenError) -> JSONResponse:
    return JSONResponse(
        {"error": exc.error, "error_description": exc.description},
        status_code=400,
        headers=NO_STORE,
    )


@router.post("/api/v1/oauth/token")
def token(
    request: Request,
    services: ServicesDep,
    request_id: RequestIdDep,
    body: Annotated[bytes, Depends(raw_body)],
) -> Response:
    """Form-encoded only (RFC 6749 section 4.1.3). A JSON body is refused rather than
    guessed at. Every answer carries ``Cache-Control: no-store``."""
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != FORM_CONTENT_TYPE:
        return _token_error(
            OAuthTokenError(
                "invalid_request", f"The token endpoint takes {FORM_CONTENT_TYPE} only."
            )
        )
    try:
        pairs = parse_qsl(body.decode("utf-8"), keep_blank_values=True, strict_parsing=False)
    except UnicodeDecodeError:
        pairs = []
    form: dict[str, str] = {}
    for key, value in pairs:
        if key in form:
            return _token_error(
                OAuthTokenError("invalid_request", f"The parameter {key!r} appears twice.")
            )
        form[key] = value
    try:
        pair = services.oauth.exchange(form, request_id)
    except OAuthTokenError as exc:
        return _token_error(exc)
    return JSONResponse(
        {
            "access_token": pair.access_token,
            "token_type": "Bearer",
            "expires_in": pair.expires_in,
            "refresh_token": pair.refresh_token,
        },
        headers=NO_STORE,
    )


# ----------------------------------------------------------------- the consent screen


@router.get("/api/v1/oauth/requests/{request_id}", dependencies=[require_scope("read")])
def read_request(
    request_id: str, request: Request, actor: ActorDep, services: ServicesDep
) -> dict[str, Any]:
    binder = request.cookies.get(REQUEST_BINDER_COOKIE)
    return services.oauth.describe_request(actor, request_id, binder)


@router.post("/api/v1/oauth/requests/{request_id}/decision", dependencies=[require_scope("read")])
def decide_request(
    request_id: str,
    body: DecisionBody,
    request: Request,
    settings: SettingsDep,
    actor: ActorDep,
    services: ServicesDep,
) -> Response:
    """Connect or Cancel. Answers JSON naming where the browser goes next, because a
    ``302`` to a ``fetch`` would be followed cross-origin and fail."""
    binder = request.cookies.get(REQUEST_BINDER_COOKIE)
    location = services.oauth.decide(
        actor, request_id, binder, approve=body.approve, principal_id=body.principal_id
    )
    response = JSONResponse({"redirect_to": location})
    response.delete_cookie(REQUEST_BINDER_COOKIE, path=REQUEST_BINDER_PATH)
    return response


# ---------------------------------------------------------------------- connected apps


@router.get("/api/v1/oauth/grants", dependencies=[require_scope("read")])
def list_grants(actor: ActorDep, services: ServicesDep, everyone: bool = False) -> dict[str, Any]:
    return {"grants": services.oauth.list_grants(actor, everyone=everyone)}


@router.delete("/api/v1/oauth/grants/{grant_id}", dependencies=[require_scope("read")])
def disconnect(grant_id: str, actor: ActorDep, services: ServicesDep) -> dict[str, Any]:
    return services.oauth.disconnect(actor, grant_id)
