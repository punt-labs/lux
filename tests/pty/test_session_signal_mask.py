"""A shell the daemon starts can be interrupted and terminated like any other."""

from __future__ import annotations

import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.pty.launchers import ENVIRONMENT_KEY, Launch, LauncherTable

pytestmark = pytest.mark.integration

# The real entry point, which blocks the stop signals while it starts. Only the
# process creator is replaced, so a session runs the command the test lists.
_REAL_ENTRY_POINT = """
import sys
from functools import partial
from unittest.mock import patch

from punt_lux.pty.__main__ import PtyEntryPoint
from punt_lux.pty.core import SessionCore
from tests.pty.launchers import TestLaunchers

socket_path = sys.argv[1]
sys.argv = ["luxd-pty", "--socket", socket_path, "--no-menu"]
core = partial(SessionCore, TestLaunchers.from_environment())
with patch("punt_lux.pty.server.SessionCore", core):
    PtyEntryPoint.main()
"""


def _wait_until(condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.02)
    pytest.fail(f"timed out waiting for {what}")


def _accepts(path: Path) -> bool:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        try:
            probe.connect(str(path))
        except OSError:
            return False
        return True


def test_a_session_child_does_not_inherit_blocked_stop_signals() -> None:
    with tempfile.TemporaryDirectory(prefix="lxmask-", dir="/tmp") as directory:
        root = Path(directory)
        home = root / "home"
        home.mkdir(mode=0o700)
        socket_path = root / "private" / "pty.sock"
        table = root / "launchers.json"
        mask = root / "mask.txt"
        daemon = subprocess.Popen(
            [sys.executable, "-c", _REAL_ENTRY_POINT, str(socket_path)],
            env={
                **os.environ,
                "HOME": str(home),
                "PYTHONPATH": str(Path(__file__).parents[2]),
                ENVIRONMENT_KEY: str(table),
            },
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            _wait_until(lambda: _accepts(socket_path), "the daemon to listen")
            Launch(socket_path, LauncherTable(table)).session(
                f"sh -c 'grep SigBlk /proc/self/status > {mask}; sleep 30'"
            )
            _wait_until(
                lambda: mask.exists() and bool(mask.read_text()),
                "the child's mask",
            )
        finally:
            daemon.send_signal(signal.SIGTERM)
            daemon.wait(timeout=10)
        found = re.search(r"SigBlk:\s*([0-9a-f]+)", mask.read_text())
        assert found is not None, "the child printed no SigBlk line"
        blocked = int(found[1], 16)
        for number in (signal.SIGINT, signal.SIGTERM):
            assert not blocked & (1 << (number - 1)), f"{number.name} is blocked"
