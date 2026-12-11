# 63: The process documents describe the current process

| | |
| --- | --- |
| Issue | #63 |
| Branch | `63-process-docs-current` |
| Spec | `AGENTS.md` "How to work here", `CONTRIBUTING.md` "One change at a time" and "Working with AI coding agents", `docs/changes/README.md` "Lifecycle" and "Working this with agents" |
| Decisions | none |
| Requirements | none |
| Depends on | nothing |

## Why

The documents say every change takes the full path and "There is no fast lane", and they
describe a separate `verify` agent run. The maintainer's process now has a light lane by
default, one adversarial pass on full-lane plans, no verifier run (CI is the independent
check), one full local test run at the end, and a pull request opened without waiting for CI.

## Premises

P1. The three documents contain "no fast lane" and a `verify` agent step. Established by
`grep -n -i "no fast lane\|verify" AGENTS.md CONTRIBUTING.md docs/changes/README.md`.

## What changes

The three documents. Documents only; no code, no tests.

## What does not change

The plan file, issue, branch, `NNN-slug` naming, two-commit closeout, merge by the maintainer
with a merge commit, and the template.

## Constraints

No em dashes. No personal names or addresses beyond `hello@glosswork.dev`.

## Checklist

- [x] Rewrite the lanes, adversarial pass, verification and test-run rules in the three documents.
- [x] Run `grep -rn -i "no fast lane" AGENTS.md CONTRIBUTING.md docs/changes/README.md`.
- [x] Run the structural tests.

## Accept

- AC1. `grep -rn -i "no fast lane" AGENTS.md CONTRIBUTING.md docs/changes/README.md` exits 1.
- AC2. `uv run pytest -q -m structural` exits 0.

## Adversarial pass

Skipped: light lane, documents only.

## Deviations from the approved plan

None.

## Durable content moved out of this plan

The three documents above.

## Accept output

- AC1: `grep -rn -i "no fast lane" AGENTS.md CONTRIBUTING.md docs/changes/README.md` exit 1.
- AC2: `uv run pytest -q -m structural` printed `107 passed, 2280 deselected`, exit 0. The full suite was not run: documents only, and the structural lane is every test that reads documentation.
