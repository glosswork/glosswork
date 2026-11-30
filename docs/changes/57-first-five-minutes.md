# 57: A new hosted customer gets from the ready email to an agent building their first type without a blank page or a missing token

| | |
| --- | --- |
| Issue | [#57](https://github.com/glosswork/glosswork/issues/57) |
| Branch | `57-first-five-minutes` |
| Spec | `PRD.md` FR-I1, FR-I4, FR-U9; `docs/DESIGN.md` 7.10 and 8.5; `docs/MCP_TOOLS.md`, "Personal access tokens" |
| Decisions | DD-15 (the request edge), DD-30 (the endpoint teaches itself), DD-41 (the UI design language) |
| Requirements | FR-I1, FR-I4, FR-U9 |
| Depends on | Nothing. Built from `main` at `e8f5121`, which is `v0.3.0`, the image the problem was seen on |

**Lane: full.** It changes how a person gets a personal access token (a security boundary), and
it changes text a customer reads, including MCP error copy, which `CONTRIBUTING.md` lists as work
that does not delegate.

**Approved by the maintainer on 2026-11-30**, on this file at `7e954c5`: Choice A is **A1**,
Choice B is **B1**, and F12's `Cache-Control: no-store` on the mint response is **added** to this
change ("What changes", item 6). A default expiry was offered and **not** chosen: first-run tokens
have no expiry, as below. The text below is the approved plan with those answers folded in.

## Why

Three things stand between the "workspace ready" email and an agent building a first type.

1. The sign-in page can show the logo and nothing else. The maintainer opened a fresh hosted
   workspace from its ready email on 2026-11-30 and saw exactly that; a reload showed the form.
2. The first screen hands the person a prompt that says "with the token I gave you", and nobody
   has given them one. The screen neither makes a token nor says where one is made.
3. The MCP endpoint, asked without a token, tells a hosted customer to run
   `python -m glosswork.admin mint-token`, a command only an operator with a shell can run.

Every new customer meets all three in their first five minutes, which is the activation path
`docs/DESIGN.md` 8.5 exists for.

## Premises

**P1. A failed `auth/modes` request leaves the sign-in page with the logo alone, with no message
and no retry.** Read at `web/src/auth/LoginPage.tsx:26`: `useQuery` for `["auth-modes"]` keeps
only `data`; lines 72 to 74 derive all three forms from `modes?.…`, so with no data none renders.
Read at `web/src/app/queryClient.ts:19`: `retry: false` for every query, so one failure is final.
**Measured** on this branch's base with a throwaway component test (written, run, deleted; not
committed) that answers `525` to `GET /api/v1/auth/modes` and renders `LoginPage` signed out:
`npx vitest run src/auth/zzProbe66.test.tsx` exited 1 on a deliberately failing `toEqual` that
printed the state: `calls: 1, forms: 0, buttons: 0, alerts: 0, text: "Glosswork"`.

**P2. A request that never answers leaves the page in the same state, indefinitely.** Read at
`web/src/api/client.ts`: `grep -n "timeout\|AbortSignal\|signal" web/src/api/client.ts` prints
nothing (exit 1), so no request carries a timeout, and while `modes` is loading the page
deliberately renders no form (`LoginPage.tsx:8-9`, and the test "shows no form at all while the
modes are loading" at `web/src/auth/LoginPage.test.tsx:235`).

**P3. The served bundle on the proof workspace is this source.** `git rev-list -n1 v0.3.0` prints
`e8f5121`, which is `main`, and `git diff --stat v0.3.0 main -- web/src src` prints nothing. The
workspace at `https://early-egret-7221.glosswork.app/login` serves `index-BbSmz3Zm.js`, and that
file (fetched read-only on 2026-11-30, 739,677 bytes) contains "with the token I gave you" once
and "You will not see this token again" once.

**P4. The workspace's `auth/modes` answer is the email-code shape.** `curl` of
`https://early-egret-7221.glosswork.app/api/v1/auth/modes` on 2026-11-30 answered `200
application/json` `{"standalone":false,"oidc":false,"email_code":true}`.

**P5. The first-run prompt names a token the person was never given, and the screen offers no
way to one.** Read at `web/src/routes/mcpUrl.ts:45-52` (`firstRunPrompt`) and
`web/src/routes/FirstRun.tsx`, whose only link is to `/workspace/schema/new`. The mint form exists
only in `web/src/setup/AccessTokensPanel.tsx`, on `/workspace/setup`. `grep -rn "token I gave you"`
over `web src tests docs` finds only `mcpUrl.ts:47`, so no test pins that text.

**P6. `/mcp` has no OAuth sign-in, so an agent gets in only with a personal access token.** `curl`
of `https://early-egret-7221.glosswork.app/.well-known/oauth-protected-resource` on 2026-11-30
answered `200 text/html`, the web app's page, not metadata.

**P7. The no-credential message names the CLI, on every deployment.** Read at
`src/glosswork/auth.py:132-136` (`_NO_CREDENTIAL_MESSAGE`), raised at line 168 for every request
with no `Authorization` header. **Measured** on the proof workspace on 2026-11-30: `POST /mcp`
`initialize` with no credential answered JSON-RPC `-32600` with exactly that text. **Only `/mcp`
ever answers this text** (F1). The REST edge calls the resolver only when an `Authorization`
header is present (`src/glosswork/middleware.py:325-326`); a REST request with no header and no
session cookie gets the middleware's own text, "This request carried no credential. Sign in, or
send a personal access token as 'Authorization: Bearer gw_pat_...'." (`middleware.py:330-334`),
which names no CLI. Measured with an app built with email codes on: `GET /api/v1/object-types`
with no header, and with an empty `Authorization` header, both answered 401 with the middleware
text; `POST /mcp` `initialize` answered the resolver text. Three assertions pin the phrase
"carried no credential" and nothing more, all on `/mcp` (`tests/test_mcp_scope.py:173` and
`:178`, `tests/test_operator_backup.py:297`). **No test pins the full self-hosted text** (F2).

**P8. `PatTokenResolver` holds no settings today.** Constructed at `src/glosswork/app.py:346` as
`PatTokenResolver(_services)`, and in fifteen test modules in the shape `PatTokenResolver(lambda: services)`
(`grep -rln "PatTokenResolver(" tests | wc -l` prints 15). `ServiceBundle`
(`src/glosswork/services/__init__.py:76`) carries no settings: a case-insensitive count of
`settings` over its class body prints 0. So a message that depends on the
deployment needs the message, or the settings, passed in at `create_app`.

**P9. "Hosted" is the email-code configuration.** The product has no single hosted flag
(`src/glosswork/config.py:98`: hosted-only behaviour is configuration of the one image).
`Settings.email_codes_enabled` (`config.py:320-322`) is true exactly when `GW_RELAY_URL` and
`GW_RELAY_TOKEN` are both set. The control plane sets both on every tenant: read at
`code/glosswork-control-plane`, `src/glosswork_control/services/tenants.py:271-272`, inside the
tenant environment that `compose_spec` builds (`grep -rn '"GW_RELAY_URL"\|"GW_RELAY_TOKEN"'
src/glosswork_control`). The reverse case cannot occur: `compose_spec` refuses to build a tenant
without a relay address (`tenants.py:249` at `99e22ff`, `raise ValueError("no relay address is
configured")`), so no hosted tenant runs with email codes off (F10). A self-hosted operator who
wires a relay is the one case that reads as hosted; for them the hosted message is also true,
since they too can mint in the web app.

**P10. A signed-in hosted customer can mint an `admin` token from the web app with their
session, through the route the Setup form already uses.** The hosted bootstrap creates the
customer's principal with `role="admin"` (read at `src/glosswork/services/bootstrap.py:147`).
`POST /api/v1/access-tokens` with a session cookie and the CSRF header is accepted:
`uv run pytest -q tests/test_auth_routes.py -k "members_session_is_accepted or
correctly_tokened_write"` exited 0, 2 passed. The scopes a caller may mint are computed in the
browser by `mintableScopes` (`AccessTokensPanel.tsx:66-70`) and enforced on the server by
`AccessTokenService._check_ceilings`.

**P11. The agent label belongs on the token for every hosted Claude surface.** Read at
`src/glosswork/migrations.py:584-592`: Claude's connector dialog accepts only approved header
names and `X-Agent-Label` is not one, so a token minted without a label leaves that agent's
writes attributed to no label.

**P12. How a harness is pointed at an address and a token is already written, in the kit.** The
connection kit's README, section "What connects without any of this", says a hosted workspace is
reached from Claude Desktop, Cowork, claude.ai and Claude mobile through "Add custom connector":
paste the address, then the token as an `Authorization` header. The kit is public: `curl -s
https://github.com/glosswork/glosswork-connect` answered 200, and its page carries the anchor
`what-connects-without-any-of-this` (both read 2026-11-30). The screen links there:
`https://github.com/glosswork/glosswork-connect#what-connects-without-any-of-this`.

**P13. No visual baseline frames the first-run screen, and the one login baseline frames the
loaded form.** `find web/e2e -name '*-darwin.png' | wc -l` prints 42; only
`login-visual-darwin.png` matches `login` and none matches `first`. `web/e2e/ui-visual.spec.ts:948-952`
waits for `login-submit` before its screenshot, so an error state that only shows on failure is
not in it. `docs/DESIGN.md` 8.5 records that first run has no baseline on purpose.
`web/e2e/first-run.spec.ts` signs in as a grantless `creator` to reach the screen against the
real server.

**P14 (clause 5 of the task). The control plane sends the "workspace ready" email only after the
workspace has answered `GET /readyz` with 200 through its own public address; it does not ask
`/api/v1/auth/modes`, and nothing keeps the workspace awake between that answer and the
person's click.** Read in `code/glosswork-control-plane` at `main` `99e22ff`, read-only:

- `src/glosswork_control/services/tenants.py:492` calls `service.provision(...)` and line 499
  calls `finish_ready` only after it returns; `finish_ready` enqueues and sends
  `workspace_ready` (or `workspace_ready_no_trial`) at lines 548 to 569.
- `src/glosswork_control/services/provisioning.py:336`: `_attempt` calls
  `self._runtime.wait_ready(handle, self._ready_timeout)` after `_attach` (line 309, which
  proves the origin lock and publishes the hostname) and before the claim and the handoff.
- `src/glosswork_control/runtime/fly/driver.py:684-695`: `wait_ready` polls `_ready_signal`
  until it is true or the timeout raises. Lines 211-217: the signal is the machine's checks
  passing **and** `_readyz_ok`. Lines 370-382: `_readyz_ok` is `GET <GW_BASE_URL>/readyz`, an
  `https://` address on the tenant's own hostname, "the road a visitor takes", answered 200.
- `src/glosswork_control/runtime/fly/render.py:171-172`: every tenant machine is rendered with
  `"autostop": "suspend"` and `"min_machines_running": 0`, so Fly may suspend an idle tenant
  after readiness and before the email is opened; the first request then wakes it.

So the email waits for the workspace to answer through its public address, on `/readyz` rather
than `/api/v1/auth/modes` (both are served by the same process; `/readyz` is the one built for
the question). **Clause 5's condition, "if it is not", is not met, and no control-plane task is
proposed by this plan.** **Not established:** why the maintainer's first request failed. CP-39's
verifier saw one `525` (Cloudflare could not complete TLS with the origin) on its first request
to the same workspace on 2026-11-30, then 200s. A suspended or cold machine that has not begun
terminating TLS when the edge's first handshake arrives fits both observations; it is one sample
and was not measured. One fact weighs against a cold machine being the whole story (F9): the page
the maintainer saw had already loaded its HTML document and its script bundle from the same
origin before `auth/modes` failed, so unless the edge served those two from a cache (not
checked), the origin answered them just before the one that failed. Whether to chase it is the dispatcher's call on the control-plane side.
The page's error state and retry (this change) is what a customer sees in either case.

## Choices for the maintainer

**Answered 2026-11-30: A1 and B1, and the no-store header added; no default expiry.** A2 and B2
are kept below as the alternatives that were weighed.

### Choice A: the wording of the first screen and of the sign-in error

**A1 (recommended).** Three numbered steps on the first screen, the prompt changed to name the
connection rather than a token, and a sign-in error that says the workspace may still be
starting:

- First screen, under the question, replacing the current paragraph:

  > Nothing is set up yet, and that is the point. Your agent builds it. Three steps:
  >
  > 1. **Make an access token** for your agent. *(the button, or the link: see Choice B)*
  > 2. **Add Glosswork to your agent** with this address and that token.
  >    [How to add it to Claude, Cursor and others](https://github.com/glosswork/glosswork-connect#what-connects-without-any-of-this)
  >    *(the address shown in mono, with a Copy button)*
  > 3. **Paste this into your agent.** *(the prompt block)*

- The prompt, changed from "Connect to {address} with the token I gave you." to:

  > Use the Glosswork connection I just added ({address}). Call describe_capabilities, then
  > ask me what I want to keep track of and build it: real field types, select options with
  > descriptions, relations where two things are genuinely different things. Write every
  > description for the agent that reads it next.

- Sign-in error, in place of the form, with one button:

  > **We could not reach your workspace.** It may still be starting up. This usually takes a
  > few seconds. *[Try again]*

- MCP no-credential message on a hosted workspace (DD-30 copy; see "What changes", item 4):

  > This request carried no credential. Send a personal access token as 'Authorization: Bearer
  > gw_pat_...'. Make one in this workspace's web app: sign in at {base URL}, open Setup, and
  > mint one under Personal access tokens.

  The agent reading this text cannot click a menu; it relays the text to a person. "{base URL}"
  is `GW_BASE_URL` with any trailing slash removed. The text does not contain the path
  `/workspace/setup`; whichever text is approved, the test reads that text as written (F3).

  Why recommended: the steps name each thing the person must do in the order they do it, which
  is exactly what the current paragraph skips; the prompt stops claiming a token was "given" in
  the chat, which matters because the token belongs in the connector's header, never in the
  conversation; and "may still be starting up" is the honest reading of the one failure seen.

**A2.** Keep the current paragraph and prompt shape and add one sentence, and use a shorter
error:

- First screen: the current paragraph, then "First, make an access token and add this workspace
  to your agent with its address and that token ([how](...))." The prompt keeps "Connect to
  {address}" and changes "with the token I gave you" to "with the access token I added".
- Sign-in error: "**This workspace is not answering.** *[Retry]*"
- MCP message: as A1.

  Costs: fewer words to approve, but the three actions run together in one sentence, and the
  error gives the person no idea whether waiting helps.

### Choice B: mint on the first screen, or one click from it

**B1 (recommended): mint on the screen.** Step 1 is a small inline form: one field, "Which agent
is this for?", prefilled `claude`, and a **Make token** button. It mints with the highest scope
the caller may hold (`admin` for an administrator or a creator, by the same `mintableScopes` rule
Setup uses), no expiry, the field's value as both the token's name and its agent label, and opens
the same dialog Setup opens: the plaintext once, "You will not see this token again. Copy it now
and store it somewhere safe.", Copy, Done. After Done, step 1 reads "Token made. You can revoke
it in Setup." with a link to `/workspace/setup`, and the form is offered again only on request
("Make another").

  Why recommended: the person is in their first five minutes and the Setup form asks four
  questions (name, scope, label, expiry), two of which they cannot answer yet; the screen asks
  one. It mints through the same `POST /api/v1/access-tokens` with the same session and the same
  server-side ceilings, so the security boundary does not move, and it puts the agent label on
  the token, which is the only way a connector-attached agent's writes are attributed (P11).
  Cost: a second place in the web app that mints, kept consistent with Setup by sharing the
  dialog and the scope rule rather than copying them. A click mints a token each time; each is
  listed and revocable in Setup, and nothing mints without a click.

  **What B1 does and does not change about the security boundary (F5).** It lets nobody mint a
  token they cannot mint today: the scope ceilings are enforced on the server
  (`AccessTokenService._check_ceilings`, `src/glosswork/services/tokens.py:424-440`), and the
  13 mint and ceiling tests in `tests/test_identity_and_tokens.py`, `tests/test_creator_role.py`
  and `tests/test_auth_routes.py` pass (`-k "mint or ceiling or member_session or
  tokened_write"`, exit 0). What it changes is the **default**. Setup's form starts at the
  *lowest* scope, `read` (`AccessTokensPanel.tsx:54` and `:195`), with no expiry; B1 starts and
  stays at the *highest*, `admin`, with no expiry. For a workspace owner an `admin` token can do
  everything the owner can over REST and MCP, including minting tokens for other people
  (`tokens.py:175`), until it is revoked. So under B1 every first-run token is an owner-level
  credential that never expires, made with one click.

**B2: one click away.** Step 1 is a link, "Make an access token", to `/workspace/setup`, where
the existing form is unchanged. Cost: no new minting UI, but the person leaves the screen that
holds the address and the prompt, faces four fields including a scope they cannot judge, and
must find their way back to `/`. Clause 3's test then follows the link and fills the Setup form.
A second cost (F5): Setup's form defaults to `read`, so a person who accepts its defaults gets a
token that connects but cannot build a type, and nothing on either screen tells them to pick
`admin`. B2 as written would need step 1's text, or Setup's default, to say so; either is a
change to approve with this choice.

**Under both options:** the prompt's job, building a type, needs `admin` scope
(`create_object_type` is `@catalog.tool("admin")`, `src/glosswork/mcp_server/tools_admin.py:81`).
A `read` token connects and answers `describe_capabilities` (`tools_read.py:487`, `read`) and is
then refused at the first type it tries to create (F5, F6). An expiry is a separate knob from
where the token is made: either option could mint with one, and this plan proposes none, since a
default lifetime for a customer's credential is the maintainer's call.

## What changes

1. **Sign-in page error state** (`web/src/auth/LoginPage.tsx`). When the `auth-modes` query is in
   error, the card shows the wordmark, the Choice A message as a `role="alert"`, and a Retry
   button that calls the query's `refetch`. The button reads "Trying…" and is disabled **only
   while a refetch the person started runs**; an automatic refetch does not change it (F7:
   measured with an 8-second hang and a 5-second interval, a fetch is in flight 67 percent of
   the time, so a button tied to `isFetching` would be disabled two thirds of the time). While
   in error the query also refetches on its own every 5 seconds (`refetchInterval` as a
   function of the query), **only while the error is one waiting can fix** (no response, the
   timeout, or a status of 500 or above) **and fewer than 24 automatic attempts have run**
   (`query.state.errorUpdateCount`), then stops and leaves the button (F7). This never stacks
   requests: TanStack Query runs at most one fetch per query, so one open tab sends at most 12
   requests a minute, and none while the tab is hidden (`refetchIntervalInBackground` stays
   `false`). The rules live in a hook or utility, not the render body. Neither path reloads the
   page. The loading state is unchanged: no form while loading, so a code workspace never
   flashes a password form.
2. **A bounded `auth/modes` request** (`web/src/api/auth.ts`). `getAuthModes` takes the query's
   `signal` and aborts after a named constant, `AUTH_MODES_TIMEOUT_MS = 8000`, so "never
   answers" becomes the error state of item 1. The timeout is an `AbortController` and a
   `setTimeout`, cleared when the request settles, with the query's signal forwarded to it by an
   `abort` listener. Not `AbortSignal.timeout` or `AbortSignal.any` (F8): measured under Vitest
   fake timers, `AbortSignal.timeout(8000)` was still not aborted after advancing 9 seconds,
   while a `setTimeout` and an `AbortController` were, so test (c) could not be written against
   the first; and `AbortSignal.any` is missing from Safari before 17.4. `apiFetch` already
   forwards `signal`, because it spreads its options into `fetch` (`web/src/api/client.ts`), so
   that file does not change. `PasswordPanel` and `PeoplePage` call the same `getAuthModes`
   under the same key and get the timeout too, which is harmless.
3. **First-run screen** (`web/src/routes/FirstRun.tsx`, `web/src/routes/mcpUrl.ts`). The Choice A
   copy, the address shown on its own with a Copy button, the link to the kit (P12), and step 1
   per Choice B. Under B1: `MintedTokenDialog` and `mintableScopes` move out of
   `AccessTokensPanel.tsx` into `web/src/setup/` modules both screens import (a move, not a
   rewrite), and a hook, `useMintFirstToken`, holds the mutation and the scope choice, so no
   logic sits in the render body (`AGENTS.md`, non-negotiable 3). The mutation invalidates
   `accessTokensQueryKey`, as Setup's does. **Both mint mutations, Setup's and first run's, set
   `gcTime: 0` and call `reset()` when the dialog is dismissed** (F4: measured on this branch's
   base, Setup's mutation cache still held the plaintext after Done, and still after the page
   unmounted). "Token made" after Done is its own boolean, never read from the mutation's
   data. The comment in `mcpUrl.ts` that calls `describe_capabilities` `admin`-scoped is
   corrected when this item rewrites it: the tool is `read` (`tools_read.py:487`); it is
   `create_object_type` that needs `admin` (F11).
4. **The no-credential message** (`src/glosswork/auth.py`). A pure function,
   `no_credential_message(settings: Settings) -> str`, returns the hosted text of Choice A when
   `settings.email_codes_enabled`, naming `GW_BASE_URL` (trailing slash removed) when it is set
   and "this workspace's web app" when it is not, in the words Choice A approves; otherwise
   `_NO_CREDENTIAL_MESSAGE`, the one existing constant, unchanged. `PatTokenResolver.__init__`
   takes an optional `no_credential_message: str` defaulting to that same constant (one copy of
   the text, not two), and `create_app` passes `no_credential_message(settings)` at
   `src/glosswork/app.py:346`; a resolver passed in through `token_resolver` is used as given.
   Both texts keep the phrase "carried no credential", which three existing assertions read
   (P7). **Only `/mcp` reaches this text** (F1): a REST request with no credential is answered
   by the middleware's own text, which names no CLI and does not change.
5. **The mint response is not stored** (`src/glosswork/routes/identity.py`, F12, added at
   approval). `POST /api/v1/access-tokens` sets `Cache-Control: no-store` on its response, as
   `routes/bootstrap.py:100` does for the bootstrap credential. It covers Setup's mint and first
   run's alike, since both use this route. The route takes FastAPI's `Response` and sets the header;
   its docstring is its OpenAPI description, so the reason is a comment rather than a docstring
   edit, and `web/src/api/schema.ts` does not move. Nothing else about the route changes: body,
   status, scope dependency, ceilings and audit.
6. **Specifications, at closeout.** `docs/DESIGN.md` 8.5 gains the steps, the token step and the
   link; 7.10's prompt copy follows. `docs/MCP_TOOLS.md`'s "Personal access tokens" paragraph
   says how the message differs on a deployment with email codes on, and
   `docs/AGENT_ONBOARDING.md` section 1's "An administrator mints the token" sentence names the
   web app beside the CLI (F11). `PRD.md` FR-I1 gains one sentence: the sign-in page says when
   the workspace could not be reached and retries.

## What does not change

- The sign-in forms themselves, the email-code flow, OIDC, and the session and CSRF rules.
- The access-token API, its ceilings, its storage and its audit. No backend route is added. The
  mint route's response gains one header and nothing else (item 5). The Setup page's form and
  table behave as before, with one exception: its mint mutation no longer keeps the plaintext in
  the query client's memory after Done (item 3, F4).
- The first-run screen's conditions: who sees it (`IndexRoute`, non-members only), the question,
  its size and colour, the server-composed address (`resolveMcpUrl`), and the schema-editor link.
- The self-hosted no-credential text, byte for byte, and every other refusal message in
  `auth.py` and `middleware.py`.
- The query client's global `retry: false`. Only the `auth-modes` query gets a refetch, and only
  while in error.
- The control plane. P14 is a reading of it; nothing there is changed by this change.
- How each harness is configured. The screen links to the kit; it does not restate it.

## Constraints

- **The token's plaintext is shown once and kept nowhere** (FR-I4). Nothing holds the plaintext
  after Done: not component state, and not the query client's mutation cache, which held it on
  this branch's base (F4). The first-run screen never puts it into the prompt, the page's text
  outside the dialog, the URL, storage or a log. If the screen unmounts with the dialog open
  (`IndexRoute` redirects as soon as a refetch finds a type), the plaintext goes with it and the
  token stays listed and revocable in Setup (F11).
- **Same ceilings on both screens.** The scope offered on first run comes from the same
  `mintableScopes` function as Setup's, and the server's `_check_ceilings` is unchanged.
- **No business logic in a render body** (non-negotiable 3): the mint and the error-retry rules
  live in hooks or utilities.
- **DD-15 holds.** No change to `AUTH_PUBLIC_PATHS`, `SCOPE_EXEMPT_PATHS` or the middleware.
- **DD-30 holds.** The MCP `instructions` and `describe_capabilities` are untouched; only the
  refusal text changes, on hosted deployments.
- **Every behaviour change ships with a test that was seen to fail first** (non-negotiable 5;
  `AGENTS.md`, Traps).

## Checklist

1. Choices A and B answered by the maintainer and folded into this plan in place.
2. Write the new assertions and run them against the unfixed tree; record how each failed:
   - `web/src/auth/LoginPage.test.tsx`: (a) `auth/modes` answers 525: the alert text and a Retry
     button are shown, no form; (b) then the handler answers the email-code modes and Retry is
     clicked: the code form appears, with `auth/modes` requested twice and no navigation; (c)
     with fake timers, a handler that never resolves: after `AUTH_MODES_TIMEOUT_MS` the alert is
     shown; (d) with the error showing and the handler now answering, advancing 5 s shows the
     form with no click; (e) `auth/modes` answers 404: the alert and Retry show, and advancing
     10 s sends no further request (F7); (f) with the handler hanging and the error showing,
     an automatic refetch in flight leaves Retry enabled (F7); (g) after 24 failed automatic
     attempts, advancing a further 10 s sends no request (F7).
   - `web/src/setup/SetupPage.test.tsx`: after Done, no mutation in the query client's mutation
     cache carries the plaintext (F4). The render helper does not return its client today, so
     the test builds its own `createQueryClient()` and provider, as the probe did. Under B1 the
     same assertion on `FirstRun.test.tsx`.
   - `web/src/routes/FirstRun.test.tsx` and `mcpUrl.test.ts`: the prompt does not contain "token
     I gave you"; the kit link is present with its exact URL; the address has its own Copy; under
     B1 the Make token form posts `{name, scope: "admin", agent_label}` and the dialog shows the
     plaintext and the warning sentence.
   - `web/e2e/first-run.spec.ts`: a new test signs in as the grantless creator, mints from the
     first screen (B1) or follows the link and mints on Setup (B2), reads the plaintext from
     `minted-token-plaintext`, calls `POST /mcp` `initialize` with it as a bearer, then
     `tools/call` `create_object_type` with it, asserting a JSON-RPC `result` and no `error` for
     each. That is "a working token": `initialize` alone succeeds for a `read` token, which
     cannot do the prompt's job (F6). Under B2 the test picks `admin` in Setup's Scope field.
   - `tests/test_pat_resolver.py`: `test_no_credential_message_hosted`: with email codes on and
     `GW_BASE_URL` set, the text equals the approved Choice A text with the base URL filled in,
     contains that URL, and does not contain `mint-token`; `test_no_credential_message_hosted_mcp`:
     an app built with codes on answers `/mcp` `initialize` with no credential with that text;
     and `test_no_credential_message_self_hosted`, **a fence, not counted as coverage** (F2):
     with codes off the text equals a **string literal** copied from `src/glosswork/auth.py` at
     `e8f5121`, never the constant itself, which would compare the text with itself.
   - `tests/test_identity_and_tokens.py`: `test_the_mint_response_is_not_stored`: `POST
     /api/v1/access-tokens` answers 201 with `Cache-Control: no-store` (F12).
   **Run on the unfixed tree, 2026-11-30, at `4df94ab` plus the new tests.** The three named
   constants were added first, values only and no behaviour (`AUTH_MODES_TIMEOUT_MS` in
   `web/src/api/auth.ts`; `AUTH_MODES_RETRY_INTERVAL_MS` and `AUTH_MODES_MAX_AUTO_RETRIES` in
   `web/src/auth/authModesRetry.ts`), so each test fails on behaviour and not on an import.
   `npx vitest run src/auth/LoginPage.test.tsx src/routes/FirstRun.test.tsx
   src/routes/mcpUrl.test.ts src/setup/SetupPage.test.tsx` exited 1: 16 failed, 60 passed.
   (a) no `role="alert"`; (b) no "Try again" button; (c) the "not yet" check before the timeout
   passed and then no alert after it; (d), (e) and (f) no alert after the 525 or 404; (g)
   `expected 1 to be 25`, one request and no automatic retry. The seven new FirstRun tests each
   failed on the first missing element (the three-step sentence, the kit link,
   `first-run-address`, the "Which agent is this for?" field, the "Make token" button). The
   prompt test: `expected 'Connect to https://northwind.glosswor…' not to contain 'token I gave
   you'`. Setup's mutation-cache test: `expected true to be false`, the cache still held the
   plaintext after Done (F4 reproduced). `uv run pytest -q tests/test_pat_resolver.py
   tests/test_identity_and_tokens.py -k "no_credential_message or mint_response_is_not_stored"`
   exited 1, 4 failed: the hosted test and the fence with `AttributeError` (no
   `no_credential_message` yet); the hosted `/mcp` test on the text, which still ended
   "...'python -m glosswork.admin mint-token'."; the no-store test with `assert None ==
   'no-store'`. The e2e test is not run on the unfixed tree: it needs the "Make token" button,
   which does not exist there, so it would fail at its first locator; it is run at step 7.
3. Extract `MintedTokenDialog` and `mintableScopes` (B1 only); run
   `npm --prefix web run test -- src/setup` and record it green before any other change. Then,
   under either option, Setup's mint mutation gets `gcTime: 0` and `reset()` on Done (F4), and
   the mutation-cache assertion turns green.
4. `getAuthModes` timeout and the `LoginPage` error state; run the LoginPage tests.
5. First-run screen and prompt; run the FirstRun and mcpUrl tests.
6. `no_credential_message` and its wiring; run the resolver tests and `tests/test_mcp_scope.py`
   and `tests/test_operator_backup.py`.
6b. `Cache-Control: no-store` on the mint route (F12); run `tests/test_identity_and_tokens.py`.
7. The e2e first-run spec, functional project.
8. Retire superseded assertions: any test reading the old paragraph or prompt.
9. The whole of every suite once (Accept AC6 to AC12), then the visual project.
   **Run 2026-11-30 at the build's last code commit (`4773760`).** AC6, `uv run pytest -q`, was
   run once as `uv run pytest -q -p no:logging` (a flag that should not have been added): exit
   1, 2382 passed, 3 xfailed, 1 failed, 1 error. The failure is `test_retired_names` flagging
   `.claude/worktrees/account-context-backend/tests/test_retired_names.py`, an untracked
   worktree outside this change that CI does not see. The error is `fixture 'caplog' not found`
   in `test_operator_usage.py::test_no_content_reaches_the_operator`, caused by that flag
   disabling pytest's logging plugin; `uv run pytest -q tests/test_operator_usage.py` without it
   exited 0, 36 passed. AC7 `uv run ruff check .` exit 0. AC8 `uv run ruff format --check .`
   exit 0. AC9 `uv run mypy src` exit 0. AC10 `npm --prefix web run test` exit 0, 111 files,
   1318 tests. AC11 `npm --prefix web run lint` exit 0 and `npm --prefix web run typecheck` exit
   0. AC12 `npm --prefix web run e2e -- --project=e2e` exit 0, 131 passed. AC13 `npm --prefix web
   run e2e -- --project=visual` exit 0, 50 passed, no baseline file changed.
10. Closeout: specifications per "What changes" item 6, this file deleted, in two commits.
    **Done 2026-11-30:** the first commit is this section and this line; the second moves the
    content named under "Durable content moved out of this plan" and deletes this file.

## Accept

Each is one command, run from the repository root, its exit code read directly.

- **AC1** (clause 1): `npm --prefix web run test -- src/auth/LoginPage.test.tsx
  --reporter=verbose` exits 0, and its output names tests (a), (c) and (e) from checklist step 2
  (D8).
- **AC2** (clause 2): the same run names tests (b), (d), (f) and (g).
- **AC3** (clause 3, the screen): `npm --prefix web run test -- src/routes/FirstRun.test.tsx
  src/routes/mcpUrl.test.ts src/setup/SetupPage.test.tsx` exits 0, including the mutation-cache
  assertion of checklist step 2 (F4).
- **AC4** (clause 3, end to end): `npm --prefix web run e2e -- --project=e2e first-run.spec.ts`
  exits 0, including the test that mints from the first screen (or Setup, under B2) and calls
  `/mcp` `initialize` and `create_object_type` with the token (F6).
- **AC5** (clause 4): `uv run pytest -q tests -k no_credential_message` exits 0 and collects at
  least the two hosted tests of checklist step 2. The self-hosted test runs in the same command
  and is a fence, not counted (F2).
- **AC5a** (F12, added at approval): `uv run pytest -q tests/test_identity_and_tokens.py -k
  mint_response_is_not_stored` exits 0 and collects one test.
- **AC5b** (clause 3, the old text is gone): `test -d web/src && ! grep -rn "token I gave you"
  web/src` exits 0.
- **AC6**: `uv run pytest -q` exits 0.
- **AC7**: `uv run ruff check .` exits 0. **AC8**: `uv run ruff format --check .` exits 0, read
  separately.
- **AC9**: `uv run mypy src` exits 0.
- **AC10**: `npm --prefix web run test` exits 0 (read the exit code, not the tally).
- **AC11**: `npm --prefix web run lint` exits 0; `npm --prefix web run typecheck` exits 0.
- **AC12**: `npm --prefix web run e2e -- --project=e2e` exits 0.
- **AC13**: the visual project, `npm --prefix web run e2e -- --project=visual`, exits 0 with the
  repaint count below.
- **Clause 5** is answered by P14 of this plan, with files and lines; there is no command.

## Baseline repaint

Expected: **0**. The one login baseline frames the loaded form (P13), which this change does not
alter, and first run has no baseline. Actual: **0**. The visual project passed (50) and
`git status --short` showed no baseline written.

## Adversarial pass

Run once, 2026-11-30, by a different agent from the planner, against `4e84e19`. Every finding
that depends on behaviour was reproduced on this branch's base with throwaway tests and scripts
(written, run, deleted; `git status --short` empty afterwards). P1 was reproduced independently:
`auth/modes` answering 525 left `{"calls":1,"forms":0,"buttons":0,"alerts":0,"text":"Glosswork"}`.

- **F1. P7 was wrong that REST answers the resolver's text.** The middleware calls the resolver
  only when an `Authorization` header is present (`middleware.py:325-326`), and an absent or
  empty header becomes `None` first, so REST answers its own text (`middleware.py:330-334`),
  which names no CLI. Measured with an app built with email codes on: REST with no header and
  with an empty header, 401 with the middleware text; `/mcp` `initialize`, the resolver text.
  `tests/test_operator_backup.py:297` is an `/mcp` assertion, not a REST one. **Disposition:**
  P7 and "What changes" item 4 corrected; the hosted text is tested on `/mcp` only. Clause 4 is
  about `/mcp`, so the change's scope does not move.
- **F2. Nothing pins the self-hosted text byte for byte, and the planned test would not have
  either.** The three existing assertions read only "carried no credential". A test that
  compares `no_credential_message(codes off)` with `_NO_CREDENTIAL_MESSAGE` compares the constant
  with itself and passes whatever the text says. **Disposition:** the self-hosted test compares
  with a string literal copied from `e8f5121`, is labelled a fence (it guards behaviour the change
  leaves alone, so it cannot fail on the unfixed tree), and is not counted in AC5. The resolver's
  default and the function's self-hosted branch both use the one constant.
- **F3. The hosted text and its test disagreed.** Choice A's draft says "sign in at {base URL},
  open Setup", while item 4 and the planned test required the path `/workspace/setup`, so the
  approved copy would have failed its own test. **Disposition:** the test asserts the approved
  text as written, the base URL in it and `mint-token` absent; the base URL is used with any
  trailing slash removed. Which words, and whether to name the path, stay in Choice A.
- **F4. A show-once token is kept in memory after Done, today, in Setup.** Measured on this
  branch's base: after minting in Setup and clicking Done, the query client's mutation cache
  still held a mutation whose data carried the plaintext; after unmounting the page it still
  did (TanStack Query keeps a finished mutation for its `gcTime`, 5 minutes by default). The
  plan's constraint "nothing holds the plaintext after Done" was false of the dialog it planned
  to share, and B1 would have added a second copy. It is memory in the same tab, not storage, a
  URL or a log; history, logs and re-renders were checked and carry nothing (the plaintext is
  never in a URL, and `web/src/api`, `setup`, `routes` and `auth` hold no `console.` call outside
  tests). See F12 for the response's caching header. **Disposition:** both mint mutations set `gcTime: 0` and call
  `reset()` on Done, "Token made" is its own boolean, and a test asserts the cache holds no
  plaintext after Done. This touches Setup under either option, recorded in "What does not
  change".
- **F5. B1 moves the default, not the boundary.** B1 lets nobody mint what they cannot mint
  today: the ceilings are server-side and their 13 tests pass. But Setup defaults to `read`
  and B1 to `admin` with no expiry, an owner-level credential from one click; and B2 as written
  sends the person to a form whose default cannot build a type. **Disposition:** both costs are
  written into Choice B, plus the note that an expiry is a separate knob. Neither option is
  picked here.
- **F6. "A working token" was proven by a call any token passes.** `initialize` succeeds for a
  `read` token, and the prompt's job needs `admin` (`create_object_type`). **Disposition:** the
  e2e test also calls `create_object_type` with the minted token (AC4).
- **F7. The auto-retry does not hammer, but it never stops, retries what waiting cannot fix,
  and would disable Retry most of the time.** Measured with a hanging request, the 8-second
  timeout and a 5-second interval: 5 requests in 60 seconds, a fetch in flight 67 percent of
  the time. TanStack Query never runs two fetches of one query at once, so a tab sends at most
  12 requests a minute on fast failures and none while hidden; a waking workspace is the point
  of those requests. But the plan's rule polled forever, also on a 4xx that "may still be
  starting up" does not describe, and tied the button to every fetch. **Disposition:** automatic
  refetch only on no response, timeout or 5xx, and at most 24 times; Retry is disabled only for
  a refetch the person started; tests (e), (f) and (g).
- **F8. The timeout as specified could not be tested as planned.** Under Vitest fake timers,
  `AbortSignal.timeout(8000)` was not aborted after advancing 9 seconds; an `AbortController`
  with `setTimeout` was. `AbortSignal.any` is missing from Safari before 17.4. And `apiFetch`
  already forwards `signal`. **Disposition:** item 2 specifies the controller and listener, and
  notes that the shared `getAuthModes` gives `PasswordPanel` and `PeoplePage` the timeout too.
- **F9. The 8-second figure and the cold-start reading are not measured on hosted.** The only
  measured start is local, 2.1 seconds to `/readyz` (`docs/PERFORMANCE.md`, "Cold start");
  `docs/PERFORMANCE.md` itself says a hosted start costs more and is not measured. A timeout too
  short costs one extra cycle: the aborted request has still woken the workspace and the next
  automatic attempt finds it up. Separately, the page had loaded its document and bundle from
  the same origin before `auth/modes` failed, which a cold machine alone does not explain well.
  **Disposition:** accepted; the constant stays named and at 8 seconds, and P14 records the
  caveat. The fix does not depend on the cause.
- **F10. P9 holds, and the gap it named is narrower than written.** Hosted tenants cannot run
  with email codes off: `compose_spec` refuses a tenant with no relay address (`tenants.py:249`
  at `99e22ff`). **Disposition:** P9 strengthened; no change to the design.
- **F11. Three smaller things.** (a) `IndexRoute` replaces first run with a redirect as soon as
  an object-types refetch finds a type, so under B1 a "Make another" dialog open while an agent
  builds can vanish before the token is copied; the token stays listed and revocable.
  **Accepted**, recorded in Constraints. (b) `mcpUrl.ts:42` calls `describe_capabilities`
  `admin`-scoped; it is `read`. **Corrected** in item 3. (c) `docs/AGENT_ONBOARDING.md` section 1
  says an administrator mints a token over the API or the CLI and does not name the web app.
  **Added** to item 6.
- **F12. The mint response carries no `Cache-Control: no-store`.** Measured: `POST
  /api/v1/access-tokens` answered 201 with the plaintext and no `Cache-Control` header, while the
  bootstrap, usage and operator-backup routes set `no-store` (`routes/bootstrap.py:100`).
  `docs/DEPLOYMENT.md`'s "do not log it" sentence is about the bootstrap claim, not this route.
  The practical risk is low: browsers and shared caches do not store a `POST` answer that
  carries no freshness information. It is true of Setup today and B1 does not change it.
  **Disposition:** reported on the task for the maintainer to add or leave. **Added at approval
  (2026-11-30)** as "What changes" item 5, with its own test and AC5a.

**Checked and not a finding.** The self-hosted text stays byte for byte under the design as
amended (F2 is how that is now proven). B1 adds no backend route and cannot mint above the
caller's ceilings. Choice A's prompt and B1's dialog keep the token out of the conversation.

**Does any of this change the design?** No new mechanism or component, and nothing new on the
full-lane list: F4 tightens an existing constraint, F7 and F8 refine item 1 and item 2, and the
rest correct premises and tests. Under `docs/changes/README.md` and the engineer brief's rule of
one pass per plan, no second pass is due.

## Deviations from the approved plan

- **D1 (step 2): the three named constants were added before the unfixed-tree run**, values
  only, so the new tests failed on behaviour and not on an unresolved import (`AGENTS.md`,
  Traps: a failure on module resolution measures nothing). Recorded under step 2.
- **D2 (step 4): "unreachable" is read from `errorUpdateCount`, not from `isError`.** Test (f)
  failed on the first build: with an automatic retry in flight, the page showed the wordmark
  alone again. TanStack Query 5 returns a query that holds no data to `status: "pending"` for
  every fetch, a retry after an error included (`fetchState` clears `error` when `data` is
  undefined), so a page keyed on `isError` went blank for the length of each retry, up to the
  8-second timeout. `useAuthModes` now reads "a request has failed and there is no answer yet"
  (`data === undefined && errorUpdateCount > 0`), which stays true through a retry and turns
  false on the first answer. The same reset also means the automatic interval re-arms after each
  failure rather than ticking on a fixed cadence: the next attempt is 5 seconds after the last
  one failed, which test (g) measures (25 requests, then none). Item 1's rules are otherwise as
  approved.
- **D3 (step 4): test (f) gained two assertions** beyond the plan's wording, because D2's defect
  is what it would have missed: the alert is still shown while the automatic retry is in
  flight, and a retry the person starts shows "Trying…" disabled with the alert still up. The
  disabled assertion was seen to fail with `disabled={false}` put in place of
  `disabled={retrying}` (`toBeDisabled` failed), then restored. It uses `fireEvent` rather than
  `userEvent`, whose own delays wait on the faked clock and timed the test out.
- **D4 (step 5): two existing FirstRun tests now read the address from `first-run-address`.**
  "prints the deployment's own MCP URL" and "falls back to the browser's origin" used
  `findByText(url)`, which found two elements once step 2 showed the address on its own beside
  the prompt. Each now asserts the URL in the address line and in the prompt. Their subject is
  unchanged; this is the retirement step 8 names, done when it went red.
- **D5 (step 6): the hosted text with no `GW_BASE_URL` reads "sign in, open Setup"**, the
  approved sentence with "at {base URL}" dropped. Item 4 asked for "this workspace's web app"
  when no base URL is set, and the approved sentence already says that, so nothing else is
  added. No hosted workspace runs without a base URL (the control plane's readiness check is
  `GET <GW_BASE_URL>/readyz`, P14), so this branch is reached only by a self-hosted operator
  who wires a relay and no base URL; it is covered by the function, not by a test.
- **D6 (step 7): the e2e test also asserts `result.isError` is not true, and that is the
  assertion that makes "a working token" fail.** The plan asked for "a JSON-RPC `result` and no
  `error`" on each call. A scope refusal is not a JSON-RPC error: with first run's hook changed
  to mint `read`, `create_object_type` answered `result` with `isError: true` and
  `insufficient_scope`, so the plan's two assertions passed and only the third failed (measured,
  `npm --prefix web run e2e -- --project=e2e first-run.spec.ts -g "builds a type"` exit 1 at
  `expect(built.result?.isError).not.toBe(true)`; the hook was restored). The test also makes
  its own grantless creator with a fresh address, because the type it builds would take first
  run away from the spec's other two tests' shared creator on a retry. The existing Copy test
  now names its button with `exact: true`, because "Copy address" also matches "Copy".
- **D7 (step 8): nothing under `web/src` quotes the old sentence, so AC5b can pass.** Two new
  comments quoted it and the new prompt test read `not.toContain("token I gave you")`, which
  AC5b's `! grep -rn "token I gave you" web/src` would have counted. The comments now describe
  the old sentence without quoting it, and the test matches `/I gave you/`, which still fails
  against the old prompt (measured: with `mcpUrl.ts` from `e8f5121` in place, the test exited 1,
  `expected 'Connect to https://northwind.glosswor…' not to match /I gave you/`; restored).
  Step 8's sweep, `grep -rn "token I gave you\|Paste this into the agent you already use\|offer
  to add your first records"` over `web/src web/e2e tests src`, finds nothing else that reads
  the old paragraph or prompt; `docs/DESIGN.md` is the closeout's (item 6).
- **D8 (step 9): AC1 and AC2 name `--reporter=verbose`.** Vitest's default reporter prints only
  the file and the tally when every test in it passes, so AC1 as written exited 0 with output
  that named no test. With `--reporter=verbose` it names all seven, (a) to (g).

## Durable content moved out of this plan

Moved in the closeout's second commit, as "What changes" item 6 says:

- `docs/DESIGN.md` 8.5 (First run): the screen is three numbered steps (make an access token,
  add Glosswork to the agent with the address and that token, paste the prompt). The token is made
  on the screen, shown once in Setup's dialog, never put in the prompt, and kept nowhere after
  Done. The prompt names the connection and not a token. A link to the connection kit stands for
  how each agent is configured. The sign-in page's unreachable state is recorded there too.
- `docs/DESIGN.md` 7.10 (Prompt block): the first-run prompt no longer claims a token was given.
- `docs/MCP_TOOLS.md`, "Personal access tokens": on a deployment with email codes on, the
  no-credential refusal points at the web app and not at the operator CLI; elsewhere it is
  unchanged. The mint response carries `Cache-Control: no-store`.
- `docs/AGENT_ONBOARDING.md` section 1: the token is minted in the web app or by the CLI.
- `PRD.md` FR-I1: the sign-in page says when the workspace could not be reached and retries.

No design decision was added or changed, so `docs/DESIGN_DECISIONS.md` is untouched.
