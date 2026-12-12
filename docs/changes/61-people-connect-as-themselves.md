# 61: People connect Claude and ChatGPT to a workspace as themselves, and OIDC sign-in uses standard discovery

| | |
| --- | --- |
| Issue | #61, https://github.com/glosswork/glosswork/issues/61 (replaces the Entra sign-in issue numbered 25 in the old tracker) |
| Branch | `61-people-connect-as-themselves` |
| Spec | PRD.md FR-I1, FR-I2, FR-I4, FR-I6, FR-I18, FR-I19; docs/DEPLOYMENT.md section 5; docs/DATA_MODEL.md (access tokens, audit); docs/MCP_TOOLS.md (error conventions); docs/AGENT_ONBOARDING.md |
| Decisions | DD-8, DD-9, DD-10, DD-11, DD-15, DD-16, DD-17, DD-18, DD-45, DD-51; one new decision, numbered at closeout (below) |
| Requirements | FR-I1, FR-I2, FR-I4, FR-I6; new FR-I20 and FR-I21 at closeout |
| Depends on | The product changes queued ahead of this one (the maintainer's ordering): this branch is rebased on `main` after they merge, and premises P3, P4, P9 and the migration number are re-read then. Nothing in this plan needs any of them. |

**Work that does not delegate, flagged for the maintainer's approval in this plan:** the
audit design (section "Audit design"), every piece of text a person or an agent reads in
the new flow (section "Copy"), and the access model, which this change deliberately does
**not** alter (P8). The filter compiler, schema engine, indexing and search are not touched.

## Why

On Claude Team and Enterprise, and on ChatGPT Business and Enterprise, only an Owner or an
admin adds a custom connector, and any header value they enter is shared by the whole
organization. A workspace connected that way records every member's change under one token's
principal and role. ChatGPT cannot connect at all, because it accepts only OAuth. And the OIDC
sign-in mode cannot sign anyone in through Microsoft Entra ID, because it appends Okta's
`/v1/authorize` and `/v1/token` to the issuer.

**The headline scenario this change exists for (the maintainer, 2026-12-11), and its first
acceptance criterion:**

1. A customer buys a hosted workspace and it is ready.
2. An administrator invites team members by email from People & agents.
3. A Claude Team or Enterprise Owner adds the connector by entering **only the workspace's
   `/mcp` address**, with OAuth as the sign-in. Nothing else is typed: no client ID, no secret,
   no token.
4. Each member clicks Connect, lands on the workspace's own sign-in page, signs in with the
   emailed code, approves Claude, and is back in Claude connected as themselves. Their changes
   carry their name; their role and grants apply.
5. Someone who was not invited cannot connect and is told why. A removed member's connection
   stops on its next request.
6. The same flow works from ChatGPT.

No identity provider is involved in the hosted scenario. Entra ID and Okta are an optional
extra for a company that wants its members to sign in with their company account: the same
flow, with the company sign-in where the emailed code was.

## Premises

Each records how it was established. Sources outside the repository were read on 2026-12-11.

- **P1. Claude picks Client ID Metadata Documents (CIMD) on its own when the authorization
  server advertises them, so the Owner types no client ID.** Read at
  https://claude.com/docs/connectors/building/authentication: "Claude normally selects CIMD
  only when your authorization server metadata advertises both
  `"client_id_metadata_document_supported": true` and `"none"` in
  `token_endpoint_auth_methods_supported`". The add-connector dialog marks the detected option
  and "Claude's OAuth client (CIMD) ... the recommended option ... You set nothing up"
  (https://claude.com/docs/connectors/custom/add-unlisted, section "Choose authentication
  settings"). On Team and Enterprise "an Owner adds the connector for the organization, and
  members then connect with their own account" (same page).
- **P2. Claude's hosted client is `https://claude.ai/oauth/mcp-oauth-client-metadata`, whose
  only redirect is `https://claude.ai/api/mcp/auth_callback`, and it is a public client.**
  Measured: `curl -sS https://claude.ai/oauth/mcp-oauth-client-metadata` returned HTTP 200
  `application/json` with `"redirect_uris":["https://claude.ai/api/mcp/auth_callback"]`,
  `"token_endpoint_auth_method":"none"`, `"client_name":"Claude"`. The URL is named in
  https://claude.com/docs/connectors/building/enterprise-managed-auth ("Claude uses the client
  ID `https://claude.ai/oauth/mcp-oauth-client-metadata/confidential_client`" for the
  confidential form, and the public form under "A grant for Claude only").
- **P3. ChatGPT prefers CIMD, publishes `https://chatgpt.com/oauth/client.json`, and uses the
  stable redirect `https://chatgpt.com/connector_platform_oauth_redirect` only when the
  authorization server returns `iss` on every authorization response (RFC 9207).** Read at
  https://developers.openai.com/apps-sdk/build/auth (no date on the page): ChatGPT "prioritizes
  CIMD when it is available"; the stable redirect is used "If your authorization server meets
  those requirements" (advertise `authorization_response_iss_parameter_supported: true` and
  "Return `iss` in every successful and error authorization response"), otherwise a per-connection
  `https://chatgpt.com/connector/oauth/{callback_id}`. Measured: `curl -sS
  https://chatgpt.com/oauth/client.json` returned HTTP 200 with
  `"redirect_uris":["https://chatgpt.com/connector_platform_oauth_redirect"]`,
  `"token_endpoint_auth_methods_supported":["none","private_key_jwt"]` and a preferred
  `"token_endpoint_auth_method":"private_key_jwt"`. The developer-mode guide
  (https://developers.openai.com/api/docs/guides/developer-mode) says CIMD supports
  "public-client token exchange (`none`)". Re-read 2026-12-11 by the adversarial pass: the auth
  page says ChatGPT's document "publishes the plural array" and "ChatGPT selects a method from
  the intersection of those sets", so a server advertising only `none` gets `none`. **Still not
  established live**; the live check (AC12) settles it, and the contingency is in "Risks". The
  same page names a second client form, `https://chatgpt.com/oauth/{callback_id}/client.json`,
  used only "for other servers", meaning those that do not meet issuer identification; this
  server always returns `iss`, so it never sees that form.
- **P4. Both clients send PKCE S256 and the RFC 8707 `resource` parameter, need a `401` with
  `WWW-Authenticate: Bearer resource_metadata=...` to start sign-in, and need a form-encoded
  token endpoint.** Claude: authentication page above ("A `401` is required to start sign-in",
  "Your `/token` endpoint must accept `Content-Type: application/x-www-form-urlencoded`",
  "10 seconds ... and up to 30 seconds for refresh token requests", "Rotate refresh tokens for
  public-client connections", "Return RFC 6749-compliant error codes ... `invalid_grant`").
  ChatGPT: auth page above ("`resource=...` to authorization and token requests",
  `code_challenge_methods_supported` with `S256` "Otherwise the server is unsupported").
- **P5. Typed client IDs are possible on both, but are the worse fit for the headline
  scenario.** Claude's dialog has "Your own OAuth client ... enter a client ID you registered
  with the server" (add-unlisted page). ChatGPT: "if static credentials are provided, then they
  will be used" (developer-mode guide). Either way the Owner must copy a value from the
  workspace's Setup page into a dialog option that is not the detected default, and a single
  typed client ID shared by Claude and ChatGPT cannot tell the two apps apart, so the token's
  agent label could not say which app made a change (done-when 5). This is the reasoning for
  the decision in "What changes", item 2.
- **P6. The MCP endpoint today answers a missing or bad credential with a JSON-RPC error
  inside an HTTP 200, and no discovery document exists.** Read at
  `src/glosswork/mcp_server/adapter.py`, `McpAdapter._dispatch`: `except TokenRefusedError as
  exc: raise MCPError(code=INVALID_REQUEST, ...)`. `grep -rn "oauth-protected-resource\|WWW-Authenticate" src`
  finds nothing (run on `932c48f`). The Desktop extension's promise that a wrong token opens no
  browser rests on this (PROD-13 notes, CONN-17).
- **P7. The OIDC flow hard-codes Okta's layout; the verifier already discovers.** Read at
  `src/glosswork/services/oidc_flow.py` (`AUTHORIZE_SUFFIX = "/v1/authorize"`, `TOKEN_SUFFIX =
  "/v1/token"`) and `src/glosswork/services/oidc.py`, `PyJwkClientJwksSource._discover`, which
  fetches `{issuer}/.well-known/openid-configuration` for `jwks_uri`. The existing tests pin the
  Okta URLs: `tests/test_oidc_flow.py:56` and `:97`, `tests/test_auth_routes.py:561`, and the
  fake identity provider `web/e2e/fake-idp.mjs` already serves a discovery document with
  `authorization_endpoint` and `token_endpoint` (lines 81 to 82).
- **P8. The access model needs no change.** An OAuth access token is an `access_tokens` row
  like a personal access token: it belongs to the person's principal and carries a scope equal
  to `role_scope(principal.role)` at mint (`src/glosswork/services/principals.py:82`), the same
  value a session derives. What a call may do stays `min(credential scope, granted level)`
  (AGENTS.md, "Authorization has three axes"; `auth.py::min_level`). `AccessService` and
  `SqliteGrantRepository` are not edited. Deactivation is already enforced per request by
  `PatTokenResolver` ("The principal this token belongs to is deactivated"), and demotion
  already sweeps tokens above the new ceiling (`role_scope` docstring, "the demotion token
  sweep"). Read, not measured; AC6 measures it.
- **P9. The audit table only admits `session` and `pat` as `auth_method`.** Read at
  `src/glosswork/migrations.py:211`: `CHECK (auth_method IN ('session', 'pat'))`. SQLite cannot
  alter a CHECK in place, so a new value means rebuilding `audit_events`.
- **P10. A signed-out deep link already returns to its path after any sign-in that stays in the
  app, but not after OIDC, and the query string is dropped.** Read at
  `web/src/auth/RequireAuth.tsx:26` (`state={{ from: location }}`) and
  `web/src/auth/LoginPage.tsx:41` to `:74` (`navigate(from?.pathname ?? "/")`). The OIDC callback
  always redirects to `/` (`src/glosswork/routes/auth.py`, `oidc_callback`). So the consent
  screen puts its request id in the **path**, and OIDC carries it through its transaction
  cookie.
- **P11. A new screen cannot take a bare top-level path.** DD-51; `/workspace/...` is the place
  for screens. Server paths are allowed, and `/.well-known/` cannot be an object type's key.
- **P12. The emailed-code page never says whether an address has an account.** Read at
  `src/glosswork/services/sign_in_codes.py:90`: "If this address can sign in here, a code is on
  its way." PROD-06 made this a requirement. The uninvited-person message keeps it (Copy, C6).
- **P13. Entra facts.** The single-tenant issuer is `https://login.microsoftonline.com/<tenant
  id>/v2.0`; groups arrive as object IDs and drop past 200, so roles come from app roles in the
  `roles` claim; `email` is in the ID token only as an optional claim. Inherited from the PROD-13
  notes, not re-read; AC11 (a real sign-in) re-establishes all three.
- **P14. ChatGPT custom connectors with OAuth need a paid ChatGPT plan.** OpenAI Help Center
  article 12584461, read 2026-12-11 ("Updated: 12 hours ago"): full MCP support is "available for
  ChatGPT Business and Enterprise/Edu customers on ChatGPT web". The pricing page
  (https://chatgpt.com/pricing) lists "Developer mode (beta)" on Plus and Pro. Whether Plus or Pro
  developer mode can complete this OAuth flow and write is not established.
- **P15. Claude refreshes on a `401` and also on its own clock, and waits 30 seconds.**
  Authentication page above, "Token refresh": "Claude refreshes tokens reactively on a `401`
  response, and proactively up to five minutes before the stored expiry", and "up to 30 seconds
  for refresh token requests" (re-read 2026-12-11). So two refreshes of one refresh token close
  together, or a retry after a lost response, are ordinary events, not attacks.
- **P16. The token's agent label is the weakest of three sources.** Read at
  `src/glosswork/actor.py`, `resolve_agent_label_id`: a tool's per-call `agent` parameter wins,
  then the `X-Agent-Label` header, then the label stored on the token (DD-17). The tools
  advertise `agent` to the model. So an OAuth call's history shows `claude` only when the model
  names no label of its own. `audit_events` stores no credential id (read at
  `src/glosswork/migrations.py:203` to `:221`).
- **P17. Session cookies are `SameSite=Lax` and no response forbids framing.** Read at
  `src/glosswork/cookies.py:49`; `grep -rni "frame-ancestors\|x-frame-options" src web/src`
  finds nothing. A Lax session cookie is not sent to a page framed by another site, so a framed
  consent screen shows a signed-out person; that is the clickjacking defence today.
- **P18. A password reset and a deactivation revoke access tokens, not anything that mints
  them.** Read at `src/glosswork/services/principals.py`, `set_password` and
  `deactivate_principal`, which call `_revoke_tokens` over `list_live_by_scope`. An OAuth
  access token is reached by that sweep (an ordinary row), but a grant's refresh token is not,
  and the next refresh would mint a fresh access token. The demotion sweep
  (`_revoke_over_scoped`) also reaches the OAuth access token row, because its `scope` is
  `admin` for an admin or creator.
- **P19. Neither client's document needs fetching at run time.** Measured 2026-12-11 by the
  adversarial pass: `curl -sS https://claude.ai/oauth/mcp-oauth-client-metadata` and
  `curl -sS https://chatgpt.com/oauth/client.json` each returned HTTP 200 with exactly one
  `redirect_uris` entry, as P2 and P3 say. Both were fetched from a home network. Whether
  either host answers a server-side fetch from a cloud provider's address, rather than a bot
  challenge, is not established, and `chatgpt.com` sits behind bot protection.

## What changes

### 1. The OIDC mode discovers its endpoints (Entra and Okta)

`OidcFlowService` reads `authorization_endpoint` and `token_endpoint` from
`{GW_OIDC_ISSUER}/.well-known/openid-configuration`, through its injected `httpx2.Client`,
checks that the document's `issuer` equals the configured issuer exactly, and caches the two
values for the process (refetched once on a failed exchange). The verifier's own discovery is
untouched. A discovery failure is an `OidcNotConfiguredError` naming the URL. Roles from Entra
need no code: `GW_OIDC_GROUP_CLAIM=roles` already reads the `roles` claim.

The Okta tests keep every assertion they make today. The one edit to them is that their mock
transport also serves Okta's discovery document, because the flow now asks for it; that is the
accepted gap against "the existing Okta tests pass unchanged" (the board's done-when 1).

### 2. The workspace is its own OAuth authorization server for `/mcp`, recognizing Claude and ChatGPT by their metadata documents

**Decision, and why (this replaces PLAN 4.6's "client id typed in"):** the authorization server
identifies clients with CIMD, for exactly two published documents, and takes no typed client ID
and no dynamic registration. With the headline scenario as the deciding criterion, CIMD is the
only option that leaves the Owner typing nothing but the address: Claude detects it and selects
it by default (P1), and ChatGPT prefers it (P3). A typed client ID makes the Owner fetch a value
from the Setup page and override the detected option, on both apps, and cannot tell Claude from
ChatGPT for the agent label (P5). Two more reasons: auto-connect (Enterprise Managed Auth), the
named follow-on, requires CIMD or an Anthropic-held client and refuses DCR; and DCR is
deprecated in the MCP specification. The cost of CIMD, a workspace fetching a URL a client names,
is removed entirely: **the workspace fetches nothing.** Each accepted client's redirect address
is pinned in the code beside its `client_id` (amended by the adversarial pass, F3).

**The two clients**, a constant in the code (adding a client or a redirect is a code change,
reviewed):

| `client_id` accepted (exact string) | Redirect accepted (exact string) | Label | Shown as |
| --- | --- | --- | --- |
| `https://claude.ai/oauth/mcp-oauth-client-metadata` | `https://claude.ai/api/mcp/auth_callback` | `claude` | Claude (claude.ai) |
| `https://chatgpt.com/oauth/client.json` | `https://chatgpt.com/connector_platform_oauth_redirect` | `chatgpt` | ChatGPT (chatgpt.com) |

Both rows are what the clients' own documents said on 2026-12-11 (P2, P3, P19). The requested
`redirect_uri` must equal the pinned one exactly. Nothing else is accepted: not ChatGPT's
callback-ID form (P3, it is used only with servers that do not return `iss`), not Claude's
`/confidential_client` document (used only when `private_key_jwt` is advertised), not Claude
Code's loopback document. **Why pinned rather than fetched:** a run-time fetch adds a network
dependency on `claude.ai` and `chatgpt.com` answering a server in a cloud provider's range
(P19: not established, and `chatgpt.com` is behind bot protection), on a self-hosted
workspace's outbound firewall, and on a cache; and it buys only that a changed redirect needs no
release. A changed redirect is rare, fails closed (C5), and is a one-line patch release. The
clients still see CIMD: the metadata advertises it and the `client_id` is the document's URL,
which is all either client checks. Done-when 4 ("a redirect the workspace has on its list")
reads this way directly.

**Endpoints**, registered only when `GW_OAUTH_ENABLED` is true (with it unset, none of these
routes exists and every one of these paths answers exactly as it does today):

| Path | Does |
| --- | --- |
| `GET /.well-known/oauth-protected-resource/mcp` and `GET /.well-known/oauth-protected-resource` | Protected resource metadata (RFC 9728): `resource` = `{GW_BASE_URL}/mcp`, `authorization_servers` = `[{GW_BASE_URL}]`, `bearer_methods_supported` = `["header"]`, `resource_name` = `Glosswork` (not the workspace name, which no unauthenticated route reveals today, F14) |
| `GET /.well-known/oauth-authorization-server` | Authorization server metadata (RFC 8414): `issuer` = `GW_BASE_URL` with no trailing slash, `authorization_endpoint` = `{issuer}/api/v1/oauth/authorize`, `token_endpoint` = `{issuer}/api/v1/oauth/token`, `response_types_supported` `["code"]`, `grant_types_supported` `["authorization_code","refresh_token"]`, `code_challenge_methods_supported` `["S256"]`, `token_endpoint_auth_methods_supported` `["none"]`, `client_id_metadata_document_supported` `true`, `authorization_response_iss_parameter_supported` `true`. No `scopes_supported`, no `registration_endpoint` |
| `GET /api/v1/oauth/authorize` | Validates the request (below), stores it as a pending request, and redirects the browser to the consent screen `/workspace/connect/<request id>` |
| `POST /api/v1/oauth/token` | `application/x-www-form-urlencoded` only. `authorization_code` with `code_verifier`, or `refresh_token`. Public clients: `client_id` required, no secret. Every answer carries `Cache-Control: no-store` (RFC 6749 section 5.1) |
| `GET /api/v1/oauth/requests/{id}` and `POST /api/v1/oauth/requests/{id}/decision` | What the consent screen reads, and its Connect or Cancel. **A session credential only**: a bearer token is refused, so no agent can approve a connection for itself |
| `GET` and `DELETE /api/v1/oauth/grants[/{id}]` | Connected apps: own by default; naming another principal goes through `_require_admin_delegation`, as `list_tokens` does |

The API paths sit under `/api/v1/` so no new top-level segment shadows an object type (P11);
the well-known paths are server paths. The public ones join `AUTH_PUBLIC_PATHS` and
`SCOPE_EXEMPT_PATHS`, which are pinned by equality, so those tests change visibly.

**The authorize request** must carry `response_type=code`, a listed `client_id`, a
`redirect_uri` in that client's document, `code_challenge` with `code_challenge_method=S256`, and
`state`. `resource`, when present, must equal `{GW_BASE_URL}/mcp` after lowercasing the host and
dropping one trailing slash; absent, it defaults to that value (the workspace has one resource).
`scope` is accepted and ignored: the token's reach is the person's role, never a requested
scope. A bad `client_id` or `redirect_uri` shows an error page and never redirects (Copy, C4 and
C5), because the redirect is not trusted yet. Every other refusal redirects to the client with
`error`, `state` and `iss` (`invalid_request`, `invalid_target`, `access_denied`). `iss` is
the metadata `issuer` byte for byte, because ChatGPT compares it as an exact string with no
normalization of case or trailing slash; one helper produces both. `code_challenge` must be 43
to 128 base64url characters. Pending requests live 10 minutes; at most 1,000 unexpired ones
exist at once (a named constant, refused beyond with `temporarily_unavailable`), and each
source address may open at most 20 in 10 minutes through the existing login limiter, so one
caller cannot fill the global cap and lock every member out (DD-18, F8).

**A pending request belongs to the browser that opened it** (F1). `/authorize` sets an
`HttpOnly`, `SameSite=Lax` cookie, `gw_oauth_req`, scoped to `/api/v1/oauth/requests`, holding
a 32-byte random binder whose SHA-256 is stored on the request. Reading the request and
deciding it both require that cookie. A consent link copied out of one browser and sent to
someone else therefore shows C8 and can mint nothing. The request id itself is 32 random bytes.

**Signing in on the way.** The consent screen is an ordinary `/workspace/...` screen, so a
signed-out person is sent to the existing sign-in page and returns to it after signing in by
emailed code or password (P10). The OIDC button on that page passes the screen's path to
`/api/v1/auth/oidc/start?return_to=...`; only a path matching `^/workspace/connect/[A-Za-z0-9_-]{1,64}$`
is accepted, it rides in the existing `gw_oidc_tx` cookie, and the callback checks it against
the same pattern again before redirecting there instead of `/`. With `GW_OAUTH_ENABLED` unset,
`return_to` is ignored (Q73). The discovered `authorization_endpoint` and `token_endpoint` must
be `https`. The sign-in page shows C6 when it was reached from a consent screen. Whatever
sign-in the workspace has is what the person sees; nothing assumes emailed codes.

**The consent screen** names the app by its host, the person by name and address, and says
what Connect does (C1). **It is shown on every connection**, even when the person already has a
grant for that app: nothing is approved silently, because the screen is the only defence
against a connection request someone else started (F1). Connect mints a single-use
authorization code (60 seconds, stored as a SHA-256 hash, bound to client, redirect, PKCE
challenge, resource and principal) and answers the SPA's request with JSON naming
`redirect_uri?code=...&state=...&iss=...`, which the screen then navigates to; a `302` to a
`fetch` would be followed cross-origin and fail. Cancel does the same with
`error=access_denied`. The decision is an ordinary SPA `fetch` carrying `X-GW-CSRF` (DD-10), it
names the principal id the screen displayed and is refused if the session's principal differs
(someone switched account in another tab), and it consumes the pending request with a
conditional `UPDATE`, so a request is decided once.

**The token endpoint.** A code is exchanged once, with the matching `client_id`, `redirect_uri`
and a `code_verifier` whose S256 equals the challenge; spending it is a conditional `UPDATE ...
WHERE used_at IS NULL` whose row count decides, so two concurrent exchanges cannot both win. A
second exchange of the same code revokes the grant it created (RFC 6749 section 4.1.2). A
`resource` on the token request, when present, must equal the code's (`invalid_target`
otherwise); ChatGPT sends it on both requests. The person must still be active when the code is
exchanged, and the token's scope is `role_scope` of the role read **inside the minting
transaction**, so a demotion committed a moment earlier is honoured. The answer is
`access_token` (`gw_oat_` prefix, one hour, `GW_OAUTH_ACCESS_TOKEN_SECONDS`, default 3600),
`token_type` `Bearer`, `expires_in`, and `refresh_token` (`gw_ort_` prefix, 30 days from its own
issue, `GW_OAUTH_REFRESH_TOKEN_DAYS`, default 30).

**Refresh rotates, with a short grace for the client's own races** (F2). A refresh needs the
grant's `client_id`, a matching `resource` if one is sent, an active person and a live grant.
Presenting a live refresh token marks it rotated and returns a new pair in the same response.
Presenting a refresh token **rotated less than 60 seconds ago** (`REFRESH_REUSE_GRACE_SECONDS`,
a named constant) returns another new pair and revokes nothing: Claude refreshes both on a
`401` and on its own clock and waits 30 seconds for an answer (P15), so a duplicate or a retry
after a lost response is normal, and treating it as theft would disconnect people at random.
Presenting one rotated longer ago than that revokes the whole grant. Each refresh token is its
own row (storage, below), so the tokens handed out inside the grace window stay valid until each
is used. The cost: a thief holding a refresh token can spend it within 60 seconds of the real
client without tripping the alarm; RFC 9700 section 4.14.2 accepts that trade. Every failure is
`400` with `invalid_grant`, `invalid_request` or `invalid_target` and an `error_description`
(C7). A refresh for a deactivated person, or a grant that was disconnected, is `invalid_grant`.

**Storage** (one new migration, numbered at build time, plus its manifest line):

- `oauth_grants`: `id`, `principal_id`, `client_id`, `agent_label`, `resource`, `created_at`,
  `last_used_at`, `revoked_at`, `revoked_reason`. One row per person per app connection.
- `oauth_refresh_tokens`: `token_hash` (primary key), `grant_id`, `issued_at`, `expires_at`,
  `rotated_at`. One row per refresh token issued; the grace rule above reads `rotated_at`.
  Rotation is a conditional `UPDATE ... WHERE rotated_at IS NULL`. Rows of revoked grants and
  rows past expiry are swept with the rest.
- `oauth_codes`: `code_hash` (primary key), `grant_params` (client, redirect, challenge,
  resource), `principal_id`, `expires_at`, `used_at`.
- `oauth_requests`: `id`, `binder_hash`, the validated authorize parameters, `expires_at`,
  `decided_at`.
- `access_tokens` gains `oauth_grant_id TEXT REFERENCES oauth_grants(id)`. An OAuth access token
  is an ordinary row (hashed, prefix, `scope` = `role_scope(role)` at mint, `expires_at` one hour,
  `agent_label` from the client), so `PatTokenResolver` resolves it with no new seam (DD-8).
  Token lists filter these rows out, as they filter upload tickets, so the Setup page's token
  list stays a list of tokens people made.

Expired codes, requests and access tokens are swept on the same schedule the product already
uses for expired sign-in codes (re-read at build; if none exists, at each token-endpoint call).

### 3. `/mcp` answers `401` where Claude and ChatGPT need it, and nowhere a pasted token would notice

An ASGI wrapper around the `/mcp` route, beside `McpPayloadEnvelope`, active only with
`GW_OAUTH_ENABLED`:

| Request carries | Answer |
| --- | --- |
| No `Authorization` header | `401`, `WWW-Authenticate: Bearer resource_metadata="{GW_BASE_URL}/.well-known/oauth-protected-resource/mcp"`, JSON body `{"error":"invalid_token","error_description": C2}` |
| A `gw_oat_` token the resolver refuses (expired, revoked, unknown, person deactivated) | `401`, the same header plus `error="invalid_token"`, so Claude refreshes or asks the person to reconnect |
| Anything else, including a wrong or revoked `gw_pat_` | Exactly today's JSON-RPC error inside a `200` |

The third row is what keeps the Desktop extension's promise (P6): a wrong pasted token never
meets a `401`, so its proxy never opens a browser. With `GW_OAUTH_ENABLED` unset, the wrapper
is not installed at all.

**An OAuth token reaches `/mcp` only.** It was issued for the resource `{GW_BASE_URL}/mcp`.
This rule is load-bearing, not tidiness (F5): without it, an OAuth access token that leaked
could call `POST /api/v1/access-tokens` and mint a personal access token that never expires, which
disconnecting the app would not touch. `TokenIdentity` gains `oauth_grant_id`, and
`RequestContextMiddleware` refuses such an identity with C3 on **every** `/api/` path, at the
point where it builds the edge actor, before any route runs. One check at the edge, rather than
one per route, means a route added later cannot forget it. An upload ticket minted through an
OAuth connection is its own row with no `oauth_grant_id`, so `create_attachment_upload` keeps
working; it lives five minutes and is not revoked by a disconnect (accepted, F15).

**The consent screen cannot be framed** (F10). The SPA fallback's response for
`/workspace/connect/*`, and every `/api/v1/oauth/*` response, carry
`Content-Security-Policy: frame-ancestors 'none'` and `X-Frame-Options: DENY`. The `Lax`
session cookie already keeps a framed screen signed out (P17); this is the second layer, kept to
these paths so no other screen's response changes.

### 4. Connected apps on the Setup page

A "Connected apps" panel on `/workspace/setup` lists the signed-in person's grants (app,
connected, last used) with Disconnect. An administrator sees a second list of everyone's, with
the person's name, and can disconnect any. Disconnecting revokes the grant and every access token
minted under it in one transaction (DD-22). **Every path that revokes all of a person's access
tokens also revokes all of their grants, in the same transaction** (F4, P18): deactivation
(`deactivate_principal`) and a password set by an administrator or by the person
(`set_password`, `change_own_password`). Otherwise the access token dies but the refresh token
mints a new one an hour later, and a reset meant to lock out a thief does not. So a removed
member's next `/mcp` call gets the `401` above and their next refresh gets `invalid_grant`.
**A role change needs nothing new:** lowering an admin or creator to member already revokes
their `admin`-scoped access tokens in the same transaction, OAuth ones included (P18), so
Claude's next call gets a `401`, it refreshes, and the new token carries the lower role's scope.
Each such sweep writes the existing `access_token` revoke event per token.

### 5. One setting turns it on

`GW_OAUTH_ENABLED` (boolean, default false). On, startup requires `GW_BASE_URL` with an
`https` scheme, or `http` on `localhost` or `127.0.0.1` only (for the test suite and the e2e
spec, which run on loopback; no outside client can reach such an address anyway, F7), and fails
naming the variable otherwise. Off, the workspace behaves exactly as
before, which a test asserts route by route (AC8). On hosted, the control plane sets it at
provisioning: that is one environment variable in the control-plane repository and is
proposed as its own task, because this branch cannot change that repository. On self-host it is
the operator's choice, and `docs/DEPLOYMENT.md` says the workspace must be reachable over public
HTTPS from Anthropic's and OpenAI's clouds for this to work.

### 6. Documentation, and moving a team off a shared token

`docs/DEPLOYMENT.md` section 5 gains an Entra subsection (the registration in "What the
maintainer enters in Entra" below, generalized) and a new section 5b, "Connecting Claude and
ChatGPT by sign-in", which says what the Owner enters (the `/mcp` address, OAuth, keep the
detected client option), what members do, what the history shows, and **how a team that started
on one shared token moves**: the Owner removes the organization's connector and adds the same
address again with OAuth (Claude cannot change a connector's sign-in in place, per the
add-unlisted page, "You can't change authentication settings after you add a connector"); each
member clicks Connect and signs in; an administrator then revokes the shared token on the Setup
page. Changes already made through the shared token keep that token's principal in the history,
because history is never rewritten. It also says that restoring a backup brings back any app connection revoked after the backup was taken, so disconnect those again (F18). `docs/AGENT_ONBOARDING.md` gains the same in one paragraph.

### Files that define CI

`.gitleaks.toml` gains rules for `gw_oat_` and `gw_ort_` beside the existing token rule, so a
leaked OAuth token fails the `secrets` job. That file defines CI (CONTRIBUTING, "The files that
define CI can weaken the checks that judge them"); the diff there is two rules and nothing else.

## Audit design (for approval)

- **One audit event when a person connects an app** (`entity_type` `oauth_grant`, action
  `create`, note naming the app), attributed to the person, `auth_method` `session`, surface
  `ui`, because the person approved it in the browser.
- **One audit event when a grant ends** (action `revoke`), with the reason in the note:
  `disconnected`, `disconnected by an administrator`, `refresh token reused`, `code reused`, or
  `person deactivated`.
- **No event per access token or per refresh.** An hourly token is a transient credential under
  the grant, as an upload ticket is under its token (`services/tokens.py`, "No audit event. A
  ticket is a transient narrowing..."). Recording each would add one row per person per hour.
- **Calls made with an OAuth token record `auth_method` `pat`**, read as "a bearer token". The
  agent label defaults to `claude` or `chatgpt`, **but it is a default, not a record**
  (corrected by the adversarial pass, F6, P16): a per-call `agent` parameter or an
  `X-Agent-Label` header outranks it (DD-17), the model can fill in `agent`, and `audit_events`
  stores no credential id. So what an audit row reliably says is **who** (the person) and
  **that a bearer token was used**; it cannot prove that the token was an OAuth one rather than
  a pasted one. What does prove a person connected an app, and when, is the grant event below
  and the Connected apps list. The alternative, a new `oauth` value, means rebuilding
  `audit_events` (P9) to change one CHECK. That rebuild is cheapest now, before any paying
  workspace exists (Q101), but it is a stored-data migration on every pilot's largest table for
  a distinction nobody has yet asked to read. **Recommendation: keep `pat`,** knowing the limit
  above. If the maintainer wants `oauth`, the plan gains one migration that rebuilds the table,
  and the build run says so before starting.

## Copy (for approval)

Every string below is shown to a person or relayed by an agent. Workspace name and person are
filled in at render time.

- **C1, consent screen.** Heading: "Connect Claude to {workspace}?" (or ChatGPT). Body: "Claude
  (claude.ai) is asking to work in {workspace} as you, {name} ({email}). It can do what you can
  do here, on the lists you have access to, and its changes show your name, marked as made with
  Claude. You can disconnect it at any time on the Setup page." Then, set apart: "Connect only
  if you clicked Connect in Claude yourself just now. If someone sent you this link, click
  Cancel." (F1.) Under the buttons: "After you connect, you go back to claude.ai." Buttons:
  "Connect" and "Cancel".
- **C2, `/mcp` with no credential, OAuth on.** "This workspace needs you to sign in. Add it as a
  connector with OAuth and click Connect, or send a personal access token as 'Authorization:
  Bearer gw_pat_...', made on the Setup page." (Keeps "carried no credential" out: the existing
  assertions read the JSON-RPC message, which is unchanged when OAuth is off.)
- **C3, an OAuth token on REST.** "This sign-in is for this workspace's MCP endpoint only. Use a
  personal access token for the REST API."
- **C4, an app this workspace does not connect to.** "This workspace connects by sign-in only to
  Claude (claude.ai) and ChatGPT (chatgpt.com). The app that sent you here is neither. To connect
  another tool, make a personal access token on the Setup page."
- **C5, an unrecognized return address.** "The app asked to return to an address this workspace
  does not recognize, so the sign-in stopped here. Go back to the app and try Connect again."
- **C6, the sign-in page reached from a consent screen.** "You are signing in to connect
  {Claude}. Only people this workspace has invited can connect. If no code arrives, ask a
  workspace administrator to invite this address." (The first and last sentences are for the
  emailed-code page; the password and OIDC forms show only the first two. Neither says whether
  the address has an account, P12.)
- **C7, token endpoint `error_description`s.** Code: "This sign-in code was already used or has
  expired. Connect again from the app." Refresh: "This connection was disconnected or has
  expired. Connect again from the app." Mismatch: "The code does not match this app or its return
  address." PKCE: "The code verifier does not match."
- **C8, an expired or unknown consent request.** "This connection request has expired. Go back to
  the app and click Connect again."
- **C9, Setup panel.** Heading "Connected apps"; empty state "No apps are connected with your
  sign-in. When you connect Claude or ChatGPT, it shows here."; confirm "Disconnect {app}? It
  stops working at once, and you can connect it again from the app."

## What does not change

- The access model: `AccessService`, `SqliteGrantRepository`, `min_level`, roles and grants (P8).
- The filter compiler, schema engine, indexing, search and storage abstraction.
- Personal access tokens, upload tickets, sessions, CSRF, and the Claude Code plugin and Desktop
  extension paths. A `gw_pat_` request to `/mcp` is answered byte for byte as today, OAuth on or
  off.
- Every behaviour of a workspace with `GW_OAUTH_ENABLED` unset.
- The emailed-code, password and OIDC sign-ins themselves, beyond the OIDC endpoint discovery and
  the return path.
- `audit_events`'s schema (if the audit design above is approved as recommended).
- OIDC's just-in-time provisioning: anyone the company's provider signs in becomes a member, as
  PLAN 4.6 decided.

## Constraints

- DD-3: all logic in a new `services/oauth.py` (`OAuthService`) and the pinned client table;
  routes and the `/mcp` wrapper are adapters.
- DD-2: SQL only in the repository layer.
- DD-4: every write carries an `ActorContext`; the grant events attribute to the person.
- DD-8: one resolver. OAuth tokens resolve through `PatTokenResolver`; no second resolver.
- DD-15: the edge fails closed; `AUTH_PUBLIC_PATHS` and `SCOPE_EXEMPT_PATHS` change by explicit
  edits to their pinned tests.
- DD-16 and DD-15: the REST refusal of OAuth tokens is one check, in `RequestContextMiddleware`
  where the edge actor is built, covering every `/api/` path (F5).
- The workspace makes no outbound request for the authorization server: no client document is
  fetched (F3). The only outbound calls this change adds are OIDC discovery to the operator's
  configured issuer.
- DD-17: the token's label is the third source in `resolve_agent_label_id`; nothing new resolves
  a label.
- DD-18 and DD-19: every bound is a setting or a named constant; client errors are 4xx.
- Same image (Q6): one setting, no fork.
- Codes, access tokens and refresh tokens are stored as SHA-256 hashes and never logged.

## Checklist

1. Write the new tests (list under Accept) and run them against the unfixed tree; record how each
   failed. The `GW_OAUTH_ENABLED`-unset fences (AC8) cannot fail there and are labelled fences.
2. OIDC discovery in `OidcFlowService`; update the Okta tests' mock to serve discovery; extend
   `web/e2e/fake-idp.mjs` with a second provider whose endpoints are not under `/v1/`.
3. Migration and manifest line; repository methods.
4. The pinned client table (`client_id`, redirect, label, display name) as one constant.
5. `OAuthService`: requests and their browser binder, codes, grants, token exchange, refresh
   rotation with the grace rule and reuse revocation, disconnect, the deactivation and password
   hooks, audit events.
6. Routes: well-known, authorize, token, requests, grants; settings and startup check; public
   path lists and their pinned tests.
7. The `/mcp` wrapper, the REST refusal in the middleware, and the anti-framing headers.
8. OIDC `return_to`.
9. Frontend: `/workspace/connect/:requestId` consent screen, the C6 line on the sign-in page,
   the Connected apps panel. Vitest for each; one Playwright spec for the whole flow (AC9).
10. `.gitleaks.toml` rules.
11. Docs: DEPLOYMENT 5 (Entra), 5b; AGENT_ONBOARDING.
12. Full local suite once (backend, both lint halves, mypy, frontend test, lint, typecheck,
    functional e2e).
13. The live checks (AC10 to AC13) on the test workspace, with the maintainer.
14. Closeout per CONTRIBUTING step 8.

## Accept

Commands run from the repository root. Test file names are the ones this change creates.

- **AC1 Headline flow, automated.** `npm --prefix web run e2e -- --project=e2e
  oauth-connect.spec.ts` exits 0. The spec runs the workspace with `GW_OAUTH_ENABLED=true` and the
  fake relay and a loopback `GW_BASE_URL`, an administrator invites `member@example.com`, the
  spec opens `/api/v1/oauth/authorize` as `https://claude.ai/oauth/mcp-oauth-client-metadata`
  with its pinned redirect, the member signs in by emailed code and connects, and Playwright's
  `page.route` intercepts the navigation to `https://claude.ai/api/mcp/auth_callback` and reads
  `code`, `state` and `iss` from it (no test-only client exists in the product, F7). The spec
  then exchanges the code, calls `tools/call create_record` on `/mcp` with no `agent` argument,
  and the record's history names the member with label `claude`. The same spec then refuses an
  uninvited address (no code is ever accepted for it, C6 is shown) and, after the administrator
  deactivates the member, gets `401` from `/mcp`.
- **AC2 Discovery and 401.** `uv run pytest -q tests/test_oauth_discovery.py` exits 0: metadata
  bodies as specified; `401` and header for no credential and for a refused `gw_oat_`; today's
  JSON-RPC answer for a wrong `gw_pat_` and for `Authorization: Bearer ` with nothing after it.
- **AC3 Authorize and consent.** `uv run pytest -q tests/test_oauth_authorize.py` exits 0:
  unknown client and bad redirect show pages and never redirect; `iss` on every redirect,
  success and error, equal to the metadata `issuer` string; wrong `resource` gives
  `invalid_target`; missing S256 and a short `code_challenge` refused; a bearer token cannot
  approve; a decision without `X-GW-CSRF` is refused; a request read or decided without its
  `gw_oauth_req` cookie, or from another browser's cookie, gets C8 and mints nothing; a request
  decided twice mints one code; a decision naming a principal other than the session's is
  refused; the consent screen is shown when a grant already exists; the per-address limit and
  the global cap; `/workspace/connect/x` and `/api/v1/oauth/authorize` carry
  `frame-ancestors 'none'`.
- **AC4 Tokens.** `uv run pytest -q tests/test_oauth_tokens.py` exits 0: JSON body refused,
  form body accepted, `Cache-Control: no-store` on every answer; code single use and its reuse
  revokes the grant; two concurrent exchanges of one code produce one token; PKCE mismatch;
  a `resource` differing from the code's gives `invalid_target`; refresh with another
  `client_id` refused; refresh rotates; the same refresh token presented again within 60 s
  returns a working pair and revokes nothing, and both pairs work; presented after 60 s it
  revokes the grant; a code exchanged after the person was deactivated is `invalid_grant`;
  expiry.
- **AC5 Clients.** `uv run pytest -q tests/test_oauth_clients.py` exits 0: exactly the two
  pinned `client_id`s are accepted, each only with its pinned redirect; ChatGPT's callback-ID
  form, Claude's `/confidential_client` and Claude Code's document are refused with C4; a
  `client_id` differing only in case or a trailing slash is refused; the authorize path makes no
  outbound HTTP request (the test client's transport raises on any).
- **AC6 Person, role and grants.** `uv run pytest -q tests/test_oauth_identity.py` exits 0: an
  OAuth token's calls carry the person's principal; a member with no grant on a type is refused
  it; demoting an admin makes their **existing** OAuth access token fail on its next call, and
  the token minted by the following refresh carries `write`; deactivation stops the next call
  and the next refresh; a password set by an administrator stops the next refresh; disconnect
  stops the next call; the token is refused with C3 on `GET /api/v1/records/{ref}` and on
  `POST /api/v1/access-tokens`, so it cannot mint a personal access token.
- **AC7 OIDC discovery.** `uv run pytest -q tests/test_oidc_flow.py tests/test_auth_routes.py`
  exits 0, including a provider whose endpoints are under `/oauth2/v2.0/` and a discovery
  document whose `issuer` differs (refused). `npm --prefix web run e2e -- --project=e2e` exits 0
  with both fake providers.
- **AC8 Off means off (fence).** `uv run pytest -q tests/test_oauth_off.py` exits 0: with the
  setting unset, each new path answers what it answers on `main` (the SPA fallback for
  well-known and `/workspace/connect`, 404 JSON for the `/api/v1/oauth/*` paths, which do not
  exist), `/mcp` without a credential answers today's JSON-RPC error, and
  `/api/v1/auth/oidc/start?return_to=/workspace/connect/x` stores no return path.
- **AC9 Whole suite.** `uv run pytest -q`; `uv run ruff check .`; `uv run ruff format --check .`;
  `uv run mypy src`; `npm --prefix web run lint`; `npm --prefix web run typecheck`;
  `npm --prefix web run test`; `npm --prefix web run e2e -- --project=e2e`. Each exit code read
  separately.
- **AC10 Discovery on the live test workspace.** `curl -si -X POST https://<test host>/mcp -H
  'Content-Type: application/json' -d '{}'` shows `401` and `resource_metadata`; `curl -s
  https://<test host>/.well-known/oauth-authorization-server` shows the metadata; both answer
  in under 10 s (`curl -w '%{time_total}'`).
- **AC11 Entra.** The maintainer signs in to the test workspace's web app with his Entra
  account, and People & agents shows him with the role his app role maps to. Recorded in the run
  report.
- **AC12 Claude and ChatGPT, live.** On the test workspace: the maintainer, as Owner, adds the
  `/mcp` address with OAuth and types nothing else; connects as a member by emailed code; asks
  Claude to create a record; the record's history shows his name, and `claude` unless Claude
  passed a label of its own (P16; the name is what this check proves); a type he has no
  grant on is refused; after an administrator deactivates him, Claude's next call fails and
  Claude asks to reconnect. The same with ChatGPT and `chatgpt`. Screenshots in the run report.
- **AC13 Desktop extension.** The kit's `.mcpb`, pointed at the test workspace with a wrong
  `gw_pat_` token, shows the token error and opens no browser.

### Accept output (2026-12-11, build run, on the build machine)

Fences: AC8 cannot fail on the tree before this change, by construction.

```
AC1  npm --prefix web run e2e -- --project=e2e oauth-connect.spec.ts      1 passed (38.5s)
AC2  uv run pytest -q tests/test_oauth_discovery.py                         11 passed
AC3  uv run pytest -q tests/test_oauth_authorize.py                         28 passed
AC4  uv run pytest -q tests/test_oauth_tokens.py                            14 passed
AC5  uv run pytest -q tests/test_oauth_clients.py                           11 passed
AC6  uv run pytest -q tests/test_oauth_identity.py                          12 passed
AC7  uv run pytest -q tests/test_oidc_flow.py tests/test_auth_routes.py     passed (in AC9)
AC8  uv run pytest -q tests/test_oauth_off.py                               17 passed (fence)
AC9  uv run pytest -q                    exit 0   2519 passed, 1 skipped, 3 xfailed
     uv run ruff check .                 exit 0   All checks passed!
     uv run ruff format --check .        exit 0   279 files already formatted
     uv run mypy src                     exit 0   no issues in 93 source files
     npm --prefix web run lint           exit 0
     npm --prefix web run typecheck      exit 0
     npm --prefix web run test           exit 0   113 files, 1333 tests passed
     npm --prefix web run e2e -- --project=e2e   exit 0   131 passed, 1 flaky
       (shell.spec.ts:140, the workspace block's live counts, passed on retry; it does not
        touch anything this change adds)
AC10-AC13  not run: they need the public test workspace, which waits on the maintainer.
```

Checklist: steps 1 to 12 done (step 1 as D9 says); step 13 waits on the maintainer; step 14 is
this closeout.

## Baseline repaint

**Measured 0.** The visual server runs with `GW_OAUTH_ENABLED` unset, so the Connected apps card
renders nothing and the Setup page is unchanged.

## Adversarial pass

Run 2026-12-11 by a different session (Opus) against `8447e50`. Claude's and OpenAI's pages
were re-read that day: https://claude.com/docs/connectors/building/authentication,
https://claude.com/docs/connectors/custom/add-unlisted, https://developers.openai.com/apps-sdk/build/auth,
https://developers.openai.com/api/docs/guides/developer-mode (none carries a date). P1, P2 and
P4 held as written; P3 was strengthened; P15 to P19 are new. Every fix below is folded into the
text above.

**High**

- **F1. A consent link or authorize link sent by someone else could connect a member's account
  to the sender's app.** The pending request was a bare id in a URL, so any signed-in person who
  opened a forwarded `/workspace/connect/<id>` could approve it, and nothing said the screen is
  never skipped. *Fixed:* the request is bound to the opening browser by the `gw_oauth_req`
  cookie; consent is shown every time; C1 tells the person to cancel a link someone sent. The
  forwarded `/authorize` address cannot be closed from the workspace side; it is a named residual
  risk in "Risks", with the defences the workspace owns. AC3.
- **F2. Strict refresh-reuse detection would disconnect people at random.** Claude refreshes on
  a `401` and on its own clock and waits 30 s (P15), so two refreshes of one token, or a retry
  after a lost answer, are ordinary; the plan treated the second as theft and revoked the grant.
  *Fixed:* a 60-second grace (`REFRESH_REUSE_GRACE_SECONDS`), one row per refresh token
  (`oauth_refresh_tokens` replaces `refresh_hash` and `previous_refresh_hash`), rotation by
  conditional `UPDATE`. AC4.
- **F3. The run-time fetch of client documents was the most fragile part of the headline.** It
  depended on `claude.ai` and `chatgpt.com` answering a cloud server (P19, not established, and
  `chatgpt.com` is behind bot protection), on a self-hoster's outbound firewall, and on a cache,
  and its same-host rule would itself refuse a legitimate move of a callback. With the client
  list already a code constant, the fetch bought only "a changed redirect needs no release".
  *Fixed:* redirects pinned beside each `client_id`; no fetch, no cache; ChatGPT's callback-ID
  form dropped (never used with a server that returns `iss`). The clients see the same CIMD
  metadata. Checklist 4, AC5, Constraints. This removes a component; it adds none, so it is not a
  design change that calls for a second pass.
- **F4. A password reset would not lock out a stolen connection.** `set_password` and
  deactivation revoke access tokens (P18), but a grant's refresh token would mint a new one an
  hour later. *Fixed:* every path that revokes all of a person's access tokens revokes their
  grants in the same transaction. AC6.

**Medium**

- **F5. The REST refusal was argued as tidiness and placed per route.** It is what stops a
  leaked OAuth token calling `POST /api/v1/access-tokens` for a never-expiring token that a
  disconnect would not reach. *Fixed:* the rationale says so, and the check moved to
  `RequestContextMiddleware`, covering every `/api/` path. AC6.
- **F6. The audit design claimed the agent label says which app.** It is the weakest of three
  sources (P16): the model's per-call `agent` or a header overrides it, and audit rows carry no
  credential id. *Fixed:* the audit section states what a row does and does not prove; AC1
  asserts the label only on a call with no `agent`; AC12 proves the person's name. The `pat`
  recommendation stands for the maintainer to approve, with the limit stated.
- **F7. AC1 could not run as written.** The startup check demanded `https`, and the e2e runs on
  loopback; the simulated client needed a test-only client seam in the product. *Fixed:* loopback
  `http` is allowed; Playwright intercepts the real pinned callback instead.
- **F8. The pending-request cap was a lock-out switch.** Anyone could fill the global 1,000 and
  stop every member connecting for 10 minutes. *Fixed:* 20 per source address per 10 minutes
  through the existing limiter, under the global cap. AC3.

**Low**

- **F9. The ChatGPT live check probably needs a paid ChatGPT business plan.** OpenAI's help
  center names Business, Enterprise and Edu for write-capable custom connectors; a third-party
  guide says Plus and Pro developer mode are read-only. Raised for the maintainer (money); see
  the run report on PROD-13. Not a design change.
- **F10. No response forbids framing.** The `Lax` session cookie already keeps a framed consent
  screen signed out (P17). *Fixed:* `frame-ancestors 'none'` and `X-Frame-Options: DENY` on
  the consent route and `/api/v1/oauth/*` only. AC3.
- **F11. Token endpoint details.** *Fixed:* `Cache-Control: no-store`; `resource` checked on the
  token and refresh requests (ChatGPT sends it on both); refresh bound to the grant's
  `client_id`; `code_challenge` length; codes and requests spent by conditional `UPDATE`; the
  person's active state and role read inside the minting transaction. AC4.
- **F12. Consent decision mechanics.** *Fixed:* the decision carries the principal id the screen
  showed and is refused if the session's differs; it answers JSON with the redirect target, since
  a `302` to a `fetch` fails cross-origin; it goes through the existing CSRF header check. AC3.
- **F13. OIDC `return_to`.** *Fixed:* re-checked at the callback, ignored with OAuth off (Q73
  fence, AC8); discovered endpoints must be `https`.
- **F14. `resource_name` would have published the workspace's name to anyone with the address.**
  No unauthenticated route reveals it today. *Fixed:* `Glosswork`.
- **F15. Upload tickets minted through an OAuth connection survive a disconnect** for their
  five-minute life. Accepted; recorded in change 3.
- **F16. Does a demoted admin's OAuth token keep admin scope?** No. The existing demotion sweep
  revokes the `admin`-scoped access token row in the same transaction, and the next refresh
  mints at the new role (P18). AC6 now asserts the existing token fails, not only the next one.
- **F17. The live test tunnel.** *Fixed:* ingress names only the workspace port, the code page
  binds to loopback, the allowed-host list includes the tunnel name, and the tunnel is deleted in
  the same run.
- **F18. Restoring an older backup brings back grants revoked since it was taken**, exactly as it
  brings back revoked personal access tokens today. Accepted; DEPLOYMENT 5b says to disconnect
  apps again after a restore.
- **F19. The `private_key_jwt` contingency would also change Claude's behaviour** (P2).
  *Fixed:* "Risks" says Claude's confidential row is pinned in the same change.

**Checked and holding:** the Desktop extension always sends its token header
(`glosswork-connect/mcpb/manifest.json` declares `Authorization:Bearer ${GLOSSWORK_TOKEN}` with
the token required), so the `401` split keeps its promise; AC13 re-checks it live. No MCP tool
mints a token. Session fixation: every sign-in already rotates the session
(`sessions.issue(replacing_cookie=...)`), and the consent screen names the signed-in person.
Sign-in enumeration: C6 keeps P12's sentence. Same image and Q73: one setting, routes and wrapper
absent when it is unset (the migration still runs, which changes no behaviour).

**For the dispatcher, not this plan:** the board's done-when 9 still asks for a second
adversarial pass on the built change and a verifier, which the 2026-12-11 process dropped.

## Deviations from the approved plan

Each is the smallest fix the code called for; none changes what a person is promised.

- **D1. Discovered OIDC endpoints may be `http` on a loopback host** (plan: `https` only). The
  end-to-end fake provider serves `http://localhost`. Elsewhere `https` is required, the same rule
  as the `GW_BASE_URL` check.
- **D2. The fake provider moved to Entra's endpoint layout instead of adding a second provider**
  (checklist 2). The app takes one issuer, so one provider at `/oauth2/v2.0/...` proves the
  non-`/v1/` path end to end; Okta's layout stays covered by `tests/test_oidc_flow.py`.
- **D3. AC1 runs on its own end-to-end server** (port 8939, administrator
  `e2e-oauth-admin@example.com`), not on the emailed-code server. Run beside
  `email-code.spec.ts`, two workers asked one address for codes at once and each read the other's
  code: both specs failed, `Expected: 1, Received: 2`. The invitee is a fresh address per attempt
  and a `creator`, so Claude can make the list it writes in (`create_object_type`); a member being
  refused an ungranted type is AC6.
- **D4. The consent redirect carries `?app=claude|chatgpt`**, so the sign-in page can name the app
  in C6 before the person can read the request. It grants nothing; the consent screen reads the
  app from the stored request.
- **D5. The OIDC transaction cookie carries the consent request id, not its path.** The callback
  rebuilds `/workspace/connect/<id>` and checks the pattern again before redirecting.
- **D6. The token handler reads its body through an async dependency** (`api_deps.raw_body`), so
  the handler stays a plain `def` as `test_every_route_handler_is_sync_def_not_async_def` requires.
- **D7. Status codes.** C3 is `401 invalid_token`; C8 and a decision naming another person are
  `409 conflict`. The signed-in OAuth routes declare `read` scope; session-only and administrator
  checks are in `OAuthService`.
- **D8. The Connected apps card learns whether the feature is on from the list's `404`**, rather
  than from a new field on `/auth/modes`. Cost: with the setting off, opening Setup makes one
  request that answers `404`.
- **D9. Checklist 1 (new tests against the unfixed tree) was not run separately.** The AC2 to AC7
  files import modules this change adds, so on the unfixed tree they fail at collection; the
  OIDC discovery tests were measured there (5 failed, the loopback one passed as a fence). The AC8
  tests are fences.
- **D10. Pinned lists the plan did not name, each widened in a visible edit:** the migration
  number lists in seven test files (the repository's convention for a new migration), the
  constant-time-comparison module set (`services/oauth.py`: PKCE and the binder), `.env.example`
  (three settings), the PRD line bound (626 to 632), and the one-attribution-primitive guard
  (`connect/ConnectPage.tsx`, which names the person inside the consent sentence; the Connected
  apps person column uses `Hand`).
- **D11. A password reset is a revoke reason of its own** (`password reset`), beside the audit
  design's five.

## Durable content moved out of this plan

At closeout, a new design decision (the next free DD number) "The workspace is its own OAuth authorization server for `/mcp`, recognizing
Claude and ChatGPT by their client metadata documents" (what changes 2 and 3, with the CIMD
reasoning); FR-I20 (connecting an app by sign-in) and FR-I21 (connected apps); DATA_MODEL (the
four tables and the new column); MCP_TOOLS (the `401` rows); DEPLOYMENT 5, 5b; AGENT_ONBOARDING.

## The test workspace for the live checks

AC10 to AC13 need a workspace on public HTTPS running this branch, before merge, which means
before any image is published. The build run serves the branch from its own machine through a
Cloudflare named tunnel at a fixed hostname under a Glosswork zone (for example
`oauth-test.glosswork.dev`): free, stable across restarts so the Entra registration and the two
connectors stay valid, and removed after. It holds test data only. It runs with
`GW_OAUTH_ENABLED=true`, `GW_AUTH_MODE=both` with the Entra settings, and emailed codes through
a local stand-in relay that shows each code on a page only the build machine serves, so the
emailed-code sign-in is exercised exactly as hosted runs it except the real email delivery, which
PROD-06 and the relay already proved. Creating the DNS record needs the maintainer's approval in
the build run.

Three rules for it (F17). The tunnel's ingress names the workspace's port and nothing else,
with a final `http_status:404` rule, and the code page binds to `127.0.0.1` on another port, so
nothing but the workspace is reachable from outside. The workspace's allowed-host list includes
the tunnel hostname, or the MCP transport answers `421`. The tunnel and its DNS record are
deleted when the live checks end, in the same run.

## What the maintainer enters in Entra

In the Microsoft Entra admin center (https://entra.microsoft.com), signed in to his own tenant:

1. **App registrations > New registration.** Name `Glosswork`. Supported account types:
   "Accounts in this organizational directory only (Single tenant)". Redirect URI: platform
   **Web**, `https://<test host>/api/v1/auth/oidc/callback`. Register.
2. **Overview.** Copy the **Application (client) ID** and the **Directory (tenant) ID**.
3. **Certificates & secrets > Client secrets > New client secret.** Any description, the expiry
   he prefers. Copy the **Value** once, into 1Password, Glosswork Operations vault, as
   "Entra Glosswork test client secret". It is never pasted into a chat or a file.
4. **Token configuration > Add optional claim.** Token type **ID**, claim `email`. Accept the
   prompt to turn on the Microsoft Graph email permission.
5. **App roles > Create app role,** twice. Allowed member types **Users/Groups**, enabled:
   - Display name `Glosswork admin`, Value `glosswork-admin`, description "Administers the
     Glosswork workspace".
   - Display name `Glosswork creator`, Value `glosswork-creator`, description "Can create
     object types in Glosswork".
6. **Enterprise applications > Glosswork > Users and groups > Add user/group.** Assign himself
   the `Glosswork admin` role, and any test member the creator role or no role (no role means
   `member`).
7. Tell the build run the tenant ID and client ID (not secret values; the client secret is read
   from 1Password by the run).

The workspace is then set with `GW_AUTH_MODE=both`, `GW_OIDC_ISSUER=https://login.microsoftonline.com/<tenant id>/v2.0`,
`GW_OIDC_CLIENT_ID=<client id>`, `GW_OIDC_CLIENT_SECRET` from 1Password,
`GW_OIDC_GROUP_CLAIM=roles`, `GW_OIDC_ADMIN_GROUPS=glosswork-admin`,
`GW_OIDC_CREATOR_GROUPS=glosswork-creator`. No Application ID URI is needed: that applies when
Entra is the authorization server Claude talks to, and here the workspace is.

## What the maintainer does for the Claude and ChatGPT checks

**Claude (his Enterprise organization).** Before: the build run has invited his address as a
`member` with no grant on one test type, and given him the code page address.

1. Organization settings > Connectors > Add > custom connector, Web. URL
   `https://<test host>/mcp`, name `Glosswork test`. Keep the detected OAuth and the detected
   client option; type nothing else. Add. (It appears in every member's list while it exists.)
2. Customize > Connectors > `Glosswork test` > Connect. On the workspace's sign-in page, enter
   his address, read the code from the build machine's code page, sign in, then Connect on the
   consent screen. Screenshot the consent screen and the "connected" state.
3. In a chat: "Create a record in <test type> titled 'from Claude'." Then open the record in the
   workspace and screenshot its history. Then ask for a record in the type he has no grant on.
4. Tell the run "deactivate me"; after it does, ask Claude for anything in the workspace and
   screenshot what happens.
5. Remove the connector afterwards.

**ChatGPT.** Needs a ChatGPT plan whose custom connectors take OAuth (Business, Enterprise or Edu
by OpenAI's help center; Plus or Pro developer mode may work and is not established, P14; which plan this check runs on is the maintainer's call, F9).

1. Plugins (or Settings > Apps > Advanced, Developer mode on), add a custom MCP server: URL
   `https://<test host>/mcp`, authentication OAuth, keep the detected client registration.
2. Steps 2 to 4 as for Claude, with ChatGPT; the history shows `chatgpt`.
3. Delete the app afterwards.

## Risks

- **ChatGPT may insist on `private_key_jwt`** (P3). If AC12 fails at the token endpoint, the fix is
  to verify ChatGPT's signed client assertion against `https://chatgpt.com/oauth/jwks.json` and
  advertise `private_key_jwt`. That adds a JWKS fetch from a fixed URL and RS256 verification,
  which the product already does for OIDC. Not built up front. Advertising `private_key_jwt`
  also lets Claude switch to its `/confidential_client` document (P2), so that fix adds Claude's
  confidential row to the pinned table at the same time, or Claude breaks.
- **A client may change its document's URL or redirect.** Either is pinned (F3), so either
  needs a patch release, and until then that client's connections fail closed with C5 or C4.
  Hosted is redeployed by Glosswork; self-hosters upgrade.
- **The forwarded authorize link (F1), residual.** Someone with their own Claude or ChatGPT
  account can add a connector for this workspace's address, start Connect, copy the authorize
  address their browser was sent to, and send it to a member. If the member signs in and clicks
  Connect, the code goes to Claude's or ChatGPT's real callback carrying the sender's `state`.
  Whether that app then completes the sender's connection, rather than refusing a `state` its
  signed-in user did not start, is the app's behaviour and is not verified here. The workspace's
  defences are the ones it can own: the screen is never skipped, C1 tells the person to cancel a
  link someone sent, the grant appears at once under Connected apps for the person and every
  administrator, and its audit event names the person and the app.
- **Claude Code, Cursor and others meet the `401`** when added by URL with no token on a workspace
  with OAuth on, start OAuth with their own client documents, and are refused with C4. They keep
  working with a pasted token, as today.
