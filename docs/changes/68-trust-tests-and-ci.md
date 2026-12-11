# 68: The tests and CI can be trusted

| | |
| --- | --- |
| Issue | #68 |
| Branch | `68-trust-tests-and-ci` |
| Spec | docs/changes/README.md, CONTRIBUTING.md "What CI runs" |
| Lane | light |

## Why

A bundle of small gaps where a green run means less than it looks: unwritten process rules,
a plan file that could reach `main`, credential-shaped literals in the container helpers,
a failing assertion that could print a live token, index-based screenshot masks, a flaky
frontend test, and an MCP transport test that differs from the wire.

## What changes

1. Process: README says a migration change runs the whole suite before believing a grep, and
   that a collected count does not prove a test ran (and what does). A structural test fails
   when a file other than the README is tracked under `docs/changes/` on `main` only. The
   clean-shutdown report carries each interrupted arm's `indexed_chunks`. A CI comment that
   justified the shards on a private-repo runner size is corrected. Both workflows pin the
   `uv` the Dockerfile ships (0.9.18; they pinned 0.12.19).
2. Merge result: the ruleset already requires a branch to be up to date before merging
   (`strict_required_status_checks_policy`), and a pull request run tests GitHub's merge of
   head into base. The reason is written in CONTRIBUTING.md and a test pins the setting. No
   workflow redesign.
3. Credentials: a test pins blank `GW_BOOTSTRAP_SECRET` as off (starts, answers
   `feature_disabled`). The container helpers generate their passwords and secrets instead of
   committing them, with a test that fails on a credential-shaped literal. Handoff
   assertions never put a response body in a failure message.
4. Frontend: visual masks name the cell; the `App.test.tsx` sidebar test uses a retrying matcher.
5. MCP transport: a refused in-memory session carries the deployment's own message, and
   `tests/test_mcp_transport.py` passes on its own.

## What does not change

Product code, the workflows' jobs and gates, `ci-ok`.

## Checklist

Items 1 to 5 above, in order, one commit each.

## Accept

- `uv run pytest -q` exits 0
- `uv run pytest -q tests/test_mcp_transport.py` exits 0
- `uv run pytest -q tests/test_bootstrap_handoff.py` exits 0
- `uv run pytest -s container_tests/test_clean_shutdown.py` exits 0 (needs Docker)
- `uv run pytest -q container_tests/test_bootstrap_handoff.py` exits 0 (needs Docker)
- `npm --prefix web run test` exits 0
- a deliberately failing handoff assertion prints no token-shaped string
