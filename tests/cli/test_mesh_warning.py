"""Report the local Hub's unsaved Room withdrawal on the actual CLI path."""

from __future__ import annotations

import os
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.kernel.hub_paths import HubPaths
from tests.pty.restart_rig import Sandbox

if TYPE_CHECKING:
    import pytest


def test_cli_reports_unsaved_off(monkeypatch: pytest.MonkeyPatch) -> None:
    sandbox = Sandbox()
    try:
        monkeypatch.setenv("HOME", str(sandbox.home))
        paths = HubPaths()
        paths.prepare()
        paths.pid_path.write_text(str(os.getpid()))
        with (
            socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server,
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            server.bind(str(paths.dir / f"mesh-{os.getpid()}.sock"))
            server.listen()
            server.settimeout(3)

            def respond() -> None:
                conn, _ = server.accept()
                with conn:
                    assert b"off" in conn.recv(1024)
                    conn.sendall(
                        b"Warning: Room sharing off. A restart may restore "
                        b"the previous choice. Retrying.\n"
                    )

            done = pool.submit(respond)
            result = CliRunner().invoke(app, ["hub", "mesh", "off"])
            assert result.exit_code == 1 and "restart may restore" in result.stderr
            done.result()
    finally:
        sandbox.remove()
