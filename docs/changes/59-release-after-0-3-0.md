# 59: The version after 0.3.0 is released, carrying change 57

| | |
| --- | --- |
| Issue | [#59](https://github.com/glosswork/glosswork/issues/59) |
| Branch | `59-release-after-0-3-0` |
| Spec | `CONTRIBUTING.md` "Releases"; `CHANGELOG.md`; `README.md` "Run it" |
| Decisions | none |
| Requirements | none |
| Depends on | Nothing unmerged. `main` at `d558495` |

## Why

Nobody can run a published image with change 57. The newest published version is 0.3.0.

## Premises

- **P1. The version is 0.3.1.** `CONTRIBUTING.md` raises `Y` for a setting renamed or removed, a
  migration that cannot be rolled back by restoring a backup, or a changed API or MCP contract.
  Change 57 does none of these. It adds a `Cache-Control: no-store` header to the mint response and
  changes the wording of one refusal on hosted workspaces, which keeps "carried no credential".
  Nothing is renamed or removed, there is no migration, and no operator has anything to do.
- **P2. Restore proof: not required.** The change touches the sign-in page, the setup screen and MCP
  messages. It does not touch backup or restore.

## What changes

`pyproject.toml`, the `glosswork` entry in `uv.lock`, the `README.md` run line, and a `CHANGELOG.md`
section for 0.3.1.

## What does not change

Product code and tests. The workflow. Nothing is published by this change: only the maintainer's tag
does that.

## Constraints

`git diff --text uv.lock` changes only the `glosswork` version line.

## Checklist

1. Make the four edits.
2. Check each changelog claim against `main`.
3. Run the Accept block on a clean checkout.
4. Close out.

## Accept

- **AC1.** `git diff --text origin/main -- uv.lock` changes one line.
- **AC2.** `uv run pytest -q -m structural`.
- **AC3.** `uv run pytest -q tests/test_release_workflow.py`.

Results at this branch's release commit, in a clean worktree: AC1 one line changed. AC2 107 passed.
AC3 13 passed. The container tests and the image build run in the release workflow.

## Adversarial pass

Skipped by the maintainer's standing rule: releases skip it.

## Deviations from the approved plan

None.

## Durable content moved out of this plan

The release text is in `CHANGELOG.md`. Nothing else.
