"""The private Hub owns its request workers through the end of teardown."""

from __future__ import annotations

import threading
from urllib.error import HTTPError

import pytest
from anyio._backends._asyncio import WorkerThread

from tests.live_luxd import http_get, running_luxd


@pytest.mark.integration
def test_hub_teardown_joins_its_request_workers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workers: list[WorkerThread] = []
    release = threading.Event()
    run, join = WorkerThread.run, WorkerThread.join

    def hold_exit(worker: WorkerThread) -> None:
        workers.append(worker)
        run(worker)
        release.wait(5)

    def finish(worker: WorkerThread, timeout: float | None = None) -> None:
        release.set()
        join(worker, timeout)

    monkeypatch.setattr(WorkerThread, "run", hold_exit)
    monkeypatch.setattr(WorkerThread, "join", finish)
    try:
        with running_luxd() as port:
            with pytest.raises(HTTPError) as refused:
                http_get(port, "/frames")
            assert refused.value.code == 401
            refused.value.close()
            assert workers
        assert release.is_set()
        assert not any(worker.is_alive() for worker in workers)
    finally:
        release.set()
        for worker in workers:
            join(worker, timeout=5)
