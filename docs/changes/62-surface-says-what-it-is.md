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
6. Docs match the product (onboarding, deployment line, AGENTS.md "AD-1 through AD-38", CODEOWNERS comment).
7. Restore into a new volume, and remove the old one only after readiness and a write succeed.

## What does not change

OAuth discovery, `/.well-known`, 401 behaviour, scopes, stored data, the access model.

## Constraints

DD-15 (the request edge fails closed), DD-18 (a bad input is a 4xx).

## Checklist

1. Add the new assertions and record how each fails on the unfixed tree.
2. Build clauses 1 to 7.
3. Run the whole suite once.

## Accept

AC1. `uv run pytest -q`
AC2. `uv run ruff check . && uv run ruff format --check .`
AC3. `uv run mypy src`
AC4. `npm --prefix web run typecheck && npm --prefix web run test`

## Adversarial pass

Skipped: light lane (Chris, 2026-12-11).

## Deviations from the approved plan

## Durable content moved out of this plan
