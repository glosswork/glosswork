"""The embedding model loads in the background so the port opens first (change 66).

A stopped hosted workspace has to accept connections before Fly's proxy gives up, and the
model load is the slow part of startup. ``/readyz`` still reports not ready until the
model is loaded, so everything that waits on it (provisioning, backup, configure, upgrade)
is unchanged.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from glosswork.app import create_app
from glosswork.config import ConfigError, Settings
from glosswork.services.embedding import (
    DeferredProvider,
    EmbeddingProvider,
    build_deferred_provider,
)
from glosswork.services.passwords import PasswordService
from tests.search_support import FakeEmbeddingProvider


class GatedLoader:
    """A loader that holds until the test lets it through."""

    def __init__(self, fail_with: Exception | None = None) -> None:
        self.gate = threading.Event()
        self.started = threading.Event()
        self.fail_with = fail_with

    def __call__(self) -> EmbeddingProvider:
        self.started.set()
        assert self.gate.wait(10), "the test never released the loader"
        if self.fail_with is not None:
            raise self.fail_with
        return FakeEmbeddingProvider()


def test_model_id_answers_without_loading() -> None:
    loader = GatedLoader()
    provider = DeferredProvider("fake-model@test", loader)
    assert provider.model_id == "fake-model@test"
    assert not provider.is_ready
    assert not loader.started.is_set()
    loader.gate.set()


def test_start_returns_at_once_and_ready_follows_the_load() -> None:
    loader = GatedLoader()
    provider = DeferredProvider("fake-model@test", loader)
    provider.start()
    assert loader.started.wait(5)
    assert not provider.is_ready
    loader.gate.set()
    assert provider.embed_query("hello")  # waits for the load, then answers
    assert provider.is_ready
    assert provider.load_error is None


def test_a_query_before_the_model_is_ready_waits_then_answers() -> None:
    loader = GatedLoader()
    provider = DeferredProvider("fake-model@test", loader)
    provider.start()
    answers: list[list[float]] = []
    thread = threading.Thread(target=lambda: answers.append(provider.embed_query("hello")))
    thread.start()
    thread.join(0.3)
    assert thread.is_alive(), "the query must wait, not fail"
    loader.gate.set()
    thread.join(5)
    assert len(answers) == 1 and len(answers[0]) == 384


def test_a_query_never_waits_on_the_model_without_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    import glosswork.services.embedding as embedding

    monkeypatch.setattr(embedding, "QUERY_WAIT_SECONDS", 0.2)
    loader = GatedLoader()
    provider = DeferredProvider("fake-model@test", loader)
    with pytest.raises(TimeoutError, match="keyword mode"):
        provider.embed_query("hello")
    loader.gate.set()
    assert provider.embed_query("hello")  # and it still works once the model is there


def test_the_load_runs_once_however_many_callers() -> None:
    calls: list[int] = []

    def loader() -> EmbeddingProvider:
        calls.append(1)
        return FakeEmbeddingProvider()

    provider = DeferredProvider("fake-model@test", loader)
    provider.start()
    provider.start()
    provider.embed_query("a")
    provider.embed_passages(["b"])
    provider.token_offsets("c d")
    assert provider.dimensions == 384
    assert calls == [1]


def test_a_failed_load_is_reported_and_re_raised_to_callers() -> None:
    loader = GatedLoader(fail_with=ConfigError("model is the wrong shape"))
    provider = DeferredProvider("fake-model@test", loader)
    provider.start()
    loader.gate.set()
    with pytest.raises(ConfigError, match="wrong shape"):
        provider.embed_query("hello")
    assert not provider.is_ready
    assert isinstance(provider.load_error, ConfigError)


def test_missing_model_files_still_fail_at_construction(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="GW_MODEL_DIR"):
        build_deferred_provider(tmp_path, "bge-small-en-v1.5")


def test_readyz_is_503_until_the_model_is_loaded(tmp_path: Path) -> None:
    loader = GatedLoader()
    provider = DeferredProvider("fake-model@test", loader)
    settings = Settings(data_dir=tmp_path / "data", embedding_enabled=True)
    app = create_app(settings, embedding_provider=provider)
    try:
        with TestClient(app) as client:
            # The app is up and answering while the model is still loading.
            assert client.get("/healthz").status_code == 200
            loading = client.get("/readyz")
            assert loading.status_code == 503
            assert loading.json() == {
                "status": "not_ready",
                "reason": "embedding model loading",
            }
            loader.gate.set()
            assert provider.embed_query("x")
            assert client.get("/readyz").status_code == 200
    finally:
        loader.gate.set()


def test_readyz_says_so_when_the_model_failed_to_load(tmp_path: Path) -> None:
    loader = GatedLoader(fail_with=ConfigError("bad model"))
    provider = DeferredProvider("fake-model@test", loader)
    settings = Settings(data_dir=tmp_path / "data", embedding_enabled=True)
    app = create_app(settings, embedding_provider=provider)
    loader.gate.set()
    with TestClient(app) as client:
        provider.start()
        assert provider._loaded.wait(5)
        failed = client.get("/readyz")
        assert failed.status_code == 503
        assert failed.json()["reason"] == "embedding model failed to load"


def test_the_dummy_hash_is_not_computed_at_construction_and_warm_computes_it() -> None:
    """Building the service bundle must not pay an Argon2 hash (1.3 s at a quarter CPU);
    ``warm`` pays it in the background, and the first ``verify_dummy`` waits if it must."""
    service = PasswordService(
        Settings(argon2_time_cost=1, argon2_memory_kib=8192, argon2_parallelism=1)
    )
    assert service._dummy is None
    service.warm()
    assert service._dummy is not None
    first = service._dummy
    service.warm()
    assert service._dummy == first
    service.verify_dummy()  # does not raise, does not recompute
    assert service._dummy == first


def test_verify_dummy_works_without_a_prior_warm() -> None:
    service = PasswordService(
        Settings(argon2_time_cost=1, argon2_memory_kib=8192, argon2_parallelism=1)
    )
    service.verify_dummy()
    assert service._dummy is not None


def test_background_work_waits_for_the_port_and_gives_up_if_nothing_listens() -> None:
    """The model load must not take CPU from the bind, so it waits for the port; where no
    server will ever answer (these tests) it stops waiting after its patience runs out."""
    import asyncio
    import socket
    import time

    from glosswork.app import _wait_until_listening

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        began = time.monotonic()
        asyncio.run(_wait_until_listening(port, patience=5.0))
        assert time.monotonic() - began < 1.0  # returned as soon as the port answered

    began = time.monotonic()
    asyncio.run(_wait_until_listening(port, patience=0.3))  # port now closed
    assert 0.25 <= time.monotonic() - began < 1.5
