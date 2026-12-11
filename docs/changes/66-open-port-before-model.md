# 66: A stopped workspace opens its port before the search model is loaded

| | |
| --- | --- |
| Issue | #66, https://github.com/glosswork/glosswork/issues/66 |
| Branch | `66-open-port-before-model` |
| Spec | PRD.md FR-P4; docs/DEPLOYMENT.md readiness; docs/PERFORMANCE.md cold start |
| Decisions | DD-32, DD-34 |
| Requirements | FR-P4 |
| Depends on | nothing |

Lane: light (PROD-67, released by Chris 2026-12-11).

## Why

On a hosted workspace, Fly's proxy gives up after about 9 s of refused connections. A stopped machine needs about 15 s before uvicorn binds the port, so the first visitor sees a Cloudflare 525 (CP-25, 2026-12-06). The bind waits for the lifespan, and the lifespan builds the whole service bundle first.

## Premises

- P1. Uvicorn binds only after the lifespan has started. Read in `app.py` `lifespan` and measured: the container log shows "Application startup complete" immediately before "Uvicorn running".
- P2. In the image at 0.25 CPU and 512 MB (a local stand-in, not Fly), the lifespan is about 3.8 s and `build_services` about 3.2 s of it. cProfile of `build_services` with a fake provider: 1.28 s in the Argon2 dummy hash (`PasswordService.__init__`), 0.32 s building the OIDC `httpx2` client. Timing of the real provider: about 1 s for the ONNX session, tokenizers and imports.
- P3. Imports before the lifespan take 6 to 12 s at that CPU limit. This change does not touch them.
- P4. The model is the only work in the lifespan whose cost on Fly is unmeasured and plausibly large (a 133 MB file read from a cold root filesystem). The Fly breakdown is not established from here (no Fly access for agents).
- P5. Only `SearchService.search` (`embed_query`) and the embedding worker (`token_offsets`, `embed_passages`) use the provider on a request or worker path. `model_id` is used by the status endpoint and the worker's start log. Read with grep over `src/`.

## What changes

1. `services/embedding.py`: a `DeferredProvider(model_id, loader)` that implements the provider protocol. `start()` runs the loader once on a daemon thread. `model_id` answers at once. `token_offsets`, `embed_query`, `embed_passages` and `dimensions` start the load if it has not started, wait for it, and re-raise the load error if it failed. `is_ready` and `load_error` report state. `build_deferred_provider(model_dir, model_name)` checks the model files exist synchronously (same `ConfigError` as today, so a missing model still fails startup at once) and returns the deferred provider over `build_provider`.
2. `services/__init__.py`: `build_services` uses `build_deferred_provider` instead of `build_provider`.
3. `app.py` lifespan: right after `build_services`, start the model load and a second daemon thread that warms the Argon2 dummy hash. `/readyz` returns 503 `{"status": "not_ready", "reason": "embedding model loading"}` while the provider is not ready, and reason `"embedding model failed to load"` if it failed.
4. `services/passwords.py`: the dummy hash is computed on first use under a lock, and `warm()` computes it. Behaviour after warm-up is identical. The only difference: a failed sign-in for an unknown address in the first seconds after a start waits for the hash to finish, so it takes one extra hash time once. This is not a way to tell known from unknown addresses beyond that boot window, and `warm()` closes the window within seconds.
5. `docs/PERFORMANCE.md` and `docs/DEPLOYMENT.md`: say what is true now.

**Search before the model is ready waits, it does not fail.** A search lands seconds after a cold start, so waiting is what the person wants. The wait ends when the model is loaded, or raises the load error (a 500 with the request id, as any unclassified failure) if loading failed. No new error code is added.

## What does not change

Migrations, bootstrap, index reconcile and the orphan sweep still run before the bind: they are quick and `/readyz` already gates on migrations. Backup, restore, the embedding worker's queue logic, the Dockerfile, and the shipped Argon2 cost settings.

## Constraints

- `/readyz` stays 503 until the model is loaded (provisioning, backup, configure, upgrade wait on it).
- A missing or wrong-dimension model must still be a loud startup failure: missing files raise before the bind; a wrong dimension or unreadable model leaves `/readyz` at 503 with the error logged.
- No change to `describe_capabilities` or any tool copy.

## Checklist

1. New tests, run against the unfixed tree to see them fail.
2. Provider, passwords, lifespan and `/readyz` changes.
3. Docs.
4. Touched tests, then the whole suite once, ruff and mypy.
5. Accept block, including cold-start measurement before and after in the image.

## Accept

- AC1. `uv run pytest -q tests/test_deferred_embedding_provider.py` passes (provider waits, fails clearly, `/readyz` 503 until loaded, missing files still raise at construction).
- AC2. `uv run pytest -q tests/test_local_accounts.py` passes, with the new test that the dummy hash is not computed at construction and is after `warm()`.
- AC3. In the built image at 0.25 CPU and 512 MB, `scripts/measure_cold_start.py`-style run: first `200` from `/healthz` is earlier than before by about the lifespan saving, and `/readyz` 200 arrives after the model is loaded. Numbers recorded in the pull request.
- AC4. `uv run pytest -q`, `uv run ruff check . && uv run ruff format --check .`, `uv run mypy src` all exit 0.

## Adversarial pass

None (light lane).

## Deviations from the approved plan

None yet.

## Durable content moved out of this plan

To `docs/PERFORMANCE.md` (cold start paragraph) and `docs/DEPLOYMENT.md` (readiness paragraph).
