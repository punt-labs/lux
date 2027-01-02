"""A real luxd on an ephemeral loopback port, and the helpers to read it."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import urllib.request
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

import anyio
import uvicorn
from anyio._backends._asyncio import WorkerThread

from punt_lux.hub.hub_store_factory import hub_display
from punt_lux.hub.luxd import build_app

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

__all__ = ["http_get", "leaf_id", "running_luxd", "until"]


@contextmanager
def running_luxd() -> Generator[int]:
    """Serve the assembled app on an ephemeral loopback port; yield the port."""
    scenes_before = set(hub_display.live_scene_ids())
    config = uvicorn.Config(build_app(), host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    loop: asyncio.AbstractEventLoop | None = None

    async def serve() -> None:
        nonlocal loop
        loop = asyncio.get_running_loop()
        await server.serve()

    thread = threading.Thread(target=lambda: anyio.run(serve), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        if not server.started:
            msg = "luxd did not start within 10s"
            raise RuntimeError(msg)
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        if thread.is_alive():
            raise RuntimeError("private Hub failed to stop within 10s")
        _join_workers(loop)
        for scene in set(hub_display.live_scene_ids()) - scenes_before:
            frame = hub_display.frames.presentation_for(scene).frame_id
            hub_display.frames.remove_frame(frame)


def _join_workers(loop: asyncio.AbstractEventLoop | None) -> None:
    # AnyIO signals workers at loop shutdown but does not join them. Only
    # wait for this server's workers, leaving concurrent test clients alone.
    deadline = time.monotonic() + 5
    for worker in threading.enumerate():
        if isinstance(worker, WorkerThread) and worker.loop is loop:
            worker.join(timeout=max(0.0, deadline - time.monotonic()))
            if worker.is_alive():
                raise RuntimeError("private Hub request worker failed to stop")


def http_get(port: int, path: str) -> str:
    """Return the body of ``GET path`` on the local luxd."""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as resp:
        return str(resp.read().decode())


def until(predicate: Callable[[], bool], *, timeout: float = 20.0) -> None:
    """Spin until the predicate holds — the work happens off-process."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError("condition not reached within timeout")


def leaf_id(port: int, label: str) -> str:
    """Return the menu leaf a display would carry back from a click on ``label``.

    The menu nests — a client sits under ``Clients`` — so the search descends
    the way the display's own decode does rather than reading one level.
    """
    menus = json.loads(http_get(port, "/menus"))["menus"]
    found = _find_leaf(menus, label)
    if found is None:
        raise AssertionError(f"no {label!r} leaf in {menus}")
    return found


def _find_leaf(entries: list[dict[str, Any]], label: str) -> str | None:
    """Return the id of the first leaf reading *label*, or None if there is none.

    ``None`` is the documented absence — the caller turns it into the assertion
    that names what it was looking for and where it looked.
    """
    for entry in entries:
        if entry.get("label") == label and "id" in entry:
            return str(entry["id"])
        nested = entry.get("items")
        if isinstance(nested, list) and (found := _find_leaf(nested, label)):
            return found
    return None
