"""Exercise owner controls over the private Hub socket without a Display."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.hub.mesh.mesh_admin import MeshAdmin
from punt_lux.kernel.hub_paths import HubPaths

if TYPE_CHECKING:
    import pytest


async def _ask(path: Path, action: str, **fields: object) -> str:
    reader, writer = await asyncio.open_unix_connection(path)
    try:
        writer.write(json.dumps({"action": action, **fields}).encode() + b"\n")
        await writer.drain()
        return (await asyncio.wait_for(reader.readline(), 5)).decode().strip()
    finally:
        writer.close()
        await writer.wait_closed()


async def _restart(home: Path) -> None:
    root = HubPaths().dir
    assert root.is_relative_to(home)
    path = root / f"mesh-{os.getpid()}.sock"
    for expected in ("off", "on for blue", "off"):
        admin = MeshAdmin("display", lambda _: None, None, MeshDispatch())
        async with admin.running():
            assert root.stat().st_mode & 0o077 == 0
            assert path.is_socket()
            assert (await _ask(path, "status")).startswith(f"Room sharing {expected}")
            if expected == "on for blue":
                assert (await _ask(path, "off")) == "Room sharing off."
            else:
                assert (await _ask(path, "on")).startswith("Error:")
                assert (await _ask(path, "status")).startswith("Room sharing off.")
                enabled = await _ask(
                    path, "on", layout="blue", host="127.0.0.1", port=8444
                )
                assert enabled.startswith("Room sharing on for blue;")
        assert not path.exists()


def test_owner_socket_restores_both_choices(monkeypatch: pytest.MonkeyPatch) -> None:
    with tempfile.TemporaryDirectory(prefix="lux-") as home:
        monkeypatch.setenv("HOME", home)
        monkeypatch.delenv("LUX_HOME", raising=False)
        asyncio.run(_restart(Path(home)))
