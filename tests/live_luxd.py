"""A real luxd on an ephemeral loopback port, and the helpers to read it."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

import anyio
import uvicorn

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
    thread = threading.Thread(target=lambda: anyio.run(server.serve), daemon=True)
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
        for scene in set(hub_display.live_scene_ids()) - scenes_before:
            frame = hub_display.frames.presentation_for(scene).frame_id
            hub_display.frames.remove_frame(frame)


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
