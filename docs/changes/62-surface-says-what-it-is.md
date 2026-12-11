# 62: The API, MCP surface and docs say clearly what they are and why they refuse

| | |
| --- | --- |
| Issue | #62 |
| Branch | `62-surface-says-what-it-is` |
| Spec | docs/MCP_TOOLS.md sections 1 and 2, docs/DEPLOYMENT.md sections 2, 4 and 6, docs/AGENT_ONBOARDING.md |
| Decisions | DD-15, DD-18 |
| Requirements | FR-M4 |
| Depends on | nothing. OAuth discovery, `/.well-known` and 401 behaviour on `/mcp` are left to the connect change |

## Why

A stranger who reads the public repo and connects an agent meets these refusals and documents
first. Seven small defects, bundled into one light change at the maintainer's direction.

## Premises

P1. A request to `/mcp` with no Authorization header is refused with a message naming the
operator command `python -m glosswork.admin mint-token` (read at `src/glosswork/auth.py`).
P2. The four SDK methods `completion/complete`, `logging/setLevel`, `resources/subscribe` and
`resources/unsubscribe` are not in `GATED_METHODS`, and an uncredentialed call to each writes an
ERROR `mcp_unclassified_exception` (reproduced by the new test on the unfixed tree).
P3. Body models under `/api/v1/` do not set `extra="forbid"`.
P4. The web client's `ApiError` carries a generic message for most refusals.
P5. A refused `Host` answers 421 `Invalid Host header`.

## What changes

1. Unauthenticated surface: the self-hosted no-credential text no longer names the CLI or the
   product; the four methods join the credential gate; `docs/MCP_TOOLS.md` names both refusal wires.
2. Tool annotations: every tool carries a `title` and a read or destructive hint, set in
   `catalog.py`; a `tools/list` test fails if one is missing; a runbook recipe for a populated
   test account.
3. Unknown body fields refused with a 4xx naming them.
4. The web UI shows the envelope's `message` for any refused write other than `version_conflict`.
5. A refused Host names the address the workspace accepts.
6. Docs match the product (onboarding, deployment line, AGENTS.md decision range, CODEOWNERS comment).
7. Restore into a new volume, and remove the old one only after readiness and a write succeed.

## What does not change

OAuth discovery, `/.well-known`, 401 behaviour, scopes, stored data, the access model.

## Constraints

DD-15 (the request edge fails closed), DD-18 (a bad input is a 4xx).

## Checklist

1. [x] Add the new assertions and record how each fails on the unfixed tree.
2. [x] Build clauses 1 to 7.
3. [x] Run the whole suite once.

## Accept

AC1. `uv run pytest -q`
AC2. `uv run ruff check . && uv run ruff format --check .`
AC3. `uv run mypy src`
AC4. `npm --prefix web run typecheck && npm --prefix web run test`

## Adversarial pass

Skipped: light lane (Chris, 2026-12-11).

## Deviations from the approved plan

- The plan was committed after the first fixes were written, not before; it was committed alone.
- AGENTS.md needed no edit: its "Where things are" table no longer carries the stale decision range, so that clause was already true on `main`.
- Clause 1 gates the four SDK methods by adding them to the credential gate, instead of registering handlers.
- Tool annotations are derived inside `ToolCatalog.tool`, so a tool cannot register without them.
- Body models share one `StrictBody` base (`extra="forbid"`); an undeclared field answers 422 naming it. The record-create route takes values as a free-form map and is unchanged.
- The Host refusal is a new `invalid_host` envelope (HTTP 421) written by the existing MCP wrapper. Not checked: whether the kit's proxy passes it through.
- Restore (`docs/DEPLOYMENT.md` section 6) is rewritten but its container proof was not run here (needs a built image); the container test file is unchanged.
- The populated test account recipe is `standup/runbooks/populated-test-account.md`, outside this repository.

## Durable content moved out of this plan
