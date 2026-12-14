"""A shell the daemon starts can be interrupted and terminated like any other."""

from __future__ import annotations

import json
import os
import shlex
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

# What the session child runs: it reports the signals it has blocked. The file
# is renamed into place so the test never reads a partial answer.
_PROBE = """
import json
import os
import signal
import sys

blocked = sorted(
    int(number) for number in signal.pthread_sigmask(signal.SIG_BLOCK, set())
)
partial = sys.argv[1] + ".partial"
with open(partial, "w") as out:
    json.dump(blocked, out)
os.replace(partial, sys.argv[1])
"""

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


def _wait_until(condition: Callable[[], bool], what: str, stderr: Path) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.02)
    pytest.fail(f"timed out waiting for {what}; daemon stderr:\n{_text(stderr)}")


def _text(path: Path) -> str:
    return path.read_text(errors="replace") if path.exists() else ""


def _accepts(path: Path) -> bool:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        try:
            probe.connect(str(path))
        except OSError:
            return False
        return True


def _stop(daemon: subprocess.Popen[bytes], stderr: Path) -> None:
    """End the daemon with SIGTERM and require the clean exit its handler gives."""
    daemon.send_signal(signal.SIGTERM)
    try:
        daemon.wait(timeout=10)
    except subprocess.TimeoutExpired:
        daemon.kill()
        daemon.wait()
        pytest.fail(f"daemon outlived SIGTERM by 10 s; stderr:\n{_text(stderr)}")
    assert daemon.returncode == 0, (
        f"daemon exited {daemon.returncode}; stderr:\n{_text(stderr)}"
    )


def test_a_session_child_does_not_inherit_blocked_stop_signals() -> None:
    with tempfile.TemporaryDirectory(prefix="lxmask-", dir="/tmp") as directory:
        root = Path(directory)
        home = root / "home"
        home.mkdir(mode=0o700)
        socket_path = root / "private" / "pty.sock"
        table = root / "launchers.json"
        mask = root / "blocked.json"
        probe = root / "probe.py"
        probe.write_text(_PROBE)
        stderr = root / "daemon.err"
        with stderr.open("wb") as err:
            daemon = subprocess.Popen(
                [sys.executable, "-c", _REAL_ENTRY_POINT, str(socket_path)],
                env={
                    **os.environ,
                    "HOME": str(home),
                    "PYTHONPATH": str(Path(__file__).parents[2]),
                    ENVIRONMENT_KEY: str(table),
                },
                stdout=subprocess.DEVNULL,
                stderr=err,
            )
        try:
            _wait_until(lambda: _accepts(socket_path), "the daemon to listen", stderr)
            command = shlex.join([sys.executable, str(probe), str(mask)])
            Launch(socket_path, LauncherTable(table)).session(command)
            _wait_until(mask.exists, "the session child's mask", stderr)
        finally:
            _stop(daemon, stderr)
        blocked = json.loads(mask.read_text())
        for number in (signal.SIGINT, signal.SIGTERM):
            assert number not in blocked, (
                f"{number.name} is blocked in the session child (blocked: "
                f"{blocked}); daemon stderr:\n{_text(stderr)}"
            )
