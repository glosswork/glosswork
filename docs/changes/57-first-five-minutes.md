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
that does not delegate. **Two design choices are put to the maintainer below ("Choices for the
maintainer") and nothing past checklist step 1 is built until both are answered.**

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
`initialize` with no credential answered JSON-RPC `-32600` with exactly that text. The same
resolver serves REST bearer requests too: `tests/test_operator_backup.py:297` asserts the phrase
on a REST route. Two tests pin the phrase "carried no credential" and nothing more
(`tests/test_mcp_scope.py:173` and `:179`, `tests/test_operator_backup.py:297`).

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
src/glosswork_control`). A self-hosted operator who wires a relay
is the one case that reads as hosted; for them the hosted message is also true, since they too
can mint in the web app.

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
and was not measured. Whether to chase it is the dispatcher's call on the control-plane side.
The page's error state and retry (this change) is what a customer sees in either case.

## Choices for the maintainer

Both are asked before building. The plan's text below is written for the recommended option of
each and changes in place if the other is chosen.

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

**B2: one click away.** Step 1 is a link, "Make an access token", to `/workspace/setup`, where
the existing form is unchanged. Cost: no new minting UI, but the person leaves the screen that
holds the address and the prompt, faces four fields including a scope they cannot judge, and
must find their way back to `/`. Clause 3's test then follows the link and fills the Setup form.

## What changes

1. **Sign-in page error state** (`web/src/auth/LoginPage.tsx`). When the `auth-modes` query is in
   error, the card shows the wordmark, the Choice A message as a `role="alert"`, and a Retry
   button that calls the query's `refetch`; the button reads "Trying…" and is disabled while the
   refetch runs. While in error the query also refetches on its own every 5 seconds
   (`refetchInterval` set only while `isError`), so the form appears without a click once the
   workspace answers. Neither path reloads the page. The loading state is unchanged: no form
   while loading, so a code workspace never flashes a password form.
2. **A bounded `auth/modes` request** (`web/src/api/auth.ts`). `getAuthModes` aborts after a
   named constant, `AUTH_MODES_TIMEOUT_MS = 8000`, through an `AbortSignal` combined with the
   query's own signal, so "never answers" becomes the error state of item 1. Only this request
   gets a timeout; `apiFetch` gains an optional `signal` pass-through if it lacks one, and
   nothing else changes in `web/src/api/client.ts`.
3. **First-run screen** (`web/src/routes/FirstRun.tsx`, `web/src/routes/mcpUrl.ts`). The Choice A
   copy, the address shown on its own with a Copy button, the link to the kit (P12), and step 1
   per Choice B. Under B1: `MintedTokenDialog` and `mintableScopes` move out of
   `AccessTokensPanel.tsx` into `web/src/setup/` modules both screens import (a move, not a
   rewrite; Setup's behaviour is unchanged), and a hook, `useMintFirstToken`, holds the mutation
   and the scope choice, so no logic sits in the render body (`AGENTS.md`, non-negotiable 3). The
   mutation invalidates `accessTokensQueryKey`, as Setup's does.
4. **The no-credential message** (`src/glosswork/auth.py`). A pure function,
   `no_credential_message(settings: Settings) -> str`, returns the hosted text of Choice A when
   `settings.email_codes_enabled`, naming `{base_url}/workspace/setup` when `GW_BASE_URL` is set
   and "this workspace's web app" when it is not; otherwise the current text, byte for byte.
   `PatTokenResolver.__init__` takes an optional `no_credential_message: str`, defaulting to the
   current text, and `create_app` passes `no_credential_message(settings)` at
   `src/glosswork/app.py:346`. Both texts keep the phrase "carried no credential", which three
   existing assertions read (P7). The same resolver answers REST bearer requests, so a hosted
   REST call with no credential gets the hosted text too; that is intended.
5. **Specifications, at closeout.** `docs/DESIGN.md` 8.5 gains the steps, the token step and the
   link; 7.10's prompt copy follows. `docs/MCP_TOOLS.md`'s "Personal access tokens" paragraph
   says how the message differs on a deployment with email codes on. `PRD.md` FR-I1 gains one
   sentence: the sign-in page says when the workspace could not be reached and retries.

## What does not change

- The sign-in forms themselves, the email-code flow, OIDC, and the session and CSRF rules.
- The access-token API, its ceilings, its storage and its audit. No backend route is added or
  changed. The Setup page's form and table behave as before.
- The first-run screen's conditions: who sees it (`IndexRoute`, non-members only), the question,
  its size and colour, the server-composed address (`resolveMcpUrl`), and the schema-editor link.
- The self-hosted no-credential text, byte for byte, and every other refusal message in
  `auth.py`.
- The query client's global `retry: false`. Only the `auth-modes` query gets a refetch, and only
  while in error.
- The control plane. P14 is a reading of it; nothing there is changed by this change.
- How each harness is configured. The screen links to the kit; it does not restate it.

## Constraints

- **The token's plaintext is shown once and kept nowhere** (FR-I4). The shared dialog keeps its
  current contract: nothing holds the plaintext after Done, and the first-run screen never puts
  it into the prompt, the page's text outside the dialog, the URL, storage or a log.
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
     form with no click.
   - `web/src/routes/FirstRun.test.tsx` and `mcpUrl.test.ts`: the prompt does not contain "token
     I gave you"; the kit link is present with its exact URL; the address has its own Copy; under
     B1 the Make token form posts `{name, scope: "admin", agent_label}` and the dialog shows the
     plaintext and the warning sentence.
   - `web/e2e/first-run.spec.ts`: a new test signs in as the grantless creator, mints from the
     first screen (B1) or follows the link and mints on Setup (B2), reads the plaintext from
     `minted-token-plaintext`, and calls `POST /mcp` `initialize` with it as a bearer, asserting
     a JSON-RPC `result` and no `error`. That is "a working token".
   - `tests/test_pat_resolver.py`: `no_credential_message`
     with email codes on and `GW_BASE_URL` set contains `/workspace/setup` and not `mint-token`;
     with codes off it equals the current text exactly; and an app built with codes on answers
     `/mcp` with no credential with the hosted text.
3. Extract `MintedTokenDialog` and `mintableScopes` (B1 only); run
   `npm --prefix web run test -- src/setup` and record it green before any other change.
4. `getAuthModes` timeout and the `LoginPage` error state; run the LoginPage tests.
5. First-run screen and prompt; run the FirstRun and mcpUrl tests.
6. `no_credential_message` and its wiring; run the resolver tests and `tests/test_mcp_scope.py`
   and `tests/test_operator_backup.py`.
7. The e2e first-run spec, functional project.
8. Retire superseded assertions: any test reading the old paragraph or prompt.
9. The whole of every suite once (Accept AC6 to AC12), then the visual project.
10. Closeout: specifications per "What changes" item 5, this file deleted, in two commits.

## Accept

Each is one command, run from the repository root, its exit code read directly.

- **AC1** (clause 1): `npm --prefix web run test -- src/auth/LoginPage.test.tsx` exits 0, and its
  output names tests (a) and (c) from checklist step 2.
- **AC2** (clause 2): the same run names tests (b) and (d).
- **AC3** (clause 3, the screen): `npm --prefix web run test -- src/routes/FirstRun.test.tsx
  src/routes/mcpUrl.test.ts` exits 0.
- **AC4** (clause 3, end to end): `npm --prefix web run e2e -- --project=e2e first-run.spec.ts`
  exits 0, including the test that mints from the first screen and calls `/mcp` with the token.
- **AC5** (clause 4): `uv run pytest -q tests -k no_credential_message` exits 0 and collects at
  least the three tests of checklist step 2.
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
alter, and first run has no baseline. Actual: not yet run.

## Adversarial pass

Not yet run. A different agent runs it once and records F1..Fn here.

## Deviations from the approved plan

None yet. The plan is not yet approved.

## Durable content moved out of this plan

Not yet. See "What changes", item 5.
