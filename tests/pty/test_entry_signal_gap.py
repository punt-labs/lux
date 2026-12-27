"""A SIGTERM that arrives as soon as the daemon is bound stops it cleanly."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

# The real entry point, with the application replaced by one that sends the
# daemon SIGTERM the moment it has bound and listened: the instant a client could
# stop it, before any code after construction has run.
_STOPPED_RIGHT_AFTER_BIND = """
import os
import signal
import sys

import punt_lux.pty.application as application
from punt_lux.pty.__main__ import PtyEntryPoint

bound = application.PtyApplication


def bind_then_receive_sigterm(path, *, menu, record):
    daemon = bound(path, menu=menu, record=record)
    os.kill(os.getpid(), signal.SIGTERM)
    return daemon


application.PtyApplication = bind_then_receive_sigterm
sys.argv = ["luxd-pty", "--socket", sys.argv[1], "--no-menu"]
PtyEntryPoint.main()
"""


# The constructor is told to stop and then fails, as a daemon does when the socket
# is taken: the exit status must be the start failure's, not the signal's.
_STOPPED_THEN_FAILED = """
import os
import signal
import sys

import punt_lux.pty.application as application
from punt_lux.pty.__main__ import PtyEntryPoint


stop = getattr(signal, sys.argv[2])


def stopped_then_failed(path, *, menu, record):
    os.kill(os.getpid(), stop)
    raise OSError("socket is taken")


application.PtyApplication = stopped_then_failed
sys.argv = ["luxd-pty", "--socket", sys.argv[1], "--no-menu"]
PtyEntryPoint.main()
"""


@pytest.mark.parametrize("name", ["SIGTERM", "SIGINT"])
def test_a_stop_during_a_failed_start_still_exits_with_the_start_failure(
    name: str,
) -> None:
    with tempfile.TemporaryDirectory(prefix="lxgap-", dir="/tmp") as directory:
        home = Path(directory) / "home"
        home.mkdir(mode=0o700)
        socket_path = Path(directory) / "private" / "pty.sock"
        done = subprocess.run(
            [sys.executable, "-c", _STOPPED_THEN_FAILED, str(socket_path), name],
            env={**os.environ, "HOME": str(home), "LUX_PTY_NO_MENU": "1"},
            capture_output=True,
            timeout=30,
            check=False,
        )
        stderr = done.stderr.decode("utf-8", "replace")
        assert done.returncode == 1, f"stderr:\n{stderr}"
        assert "luxd-pty: socket is taken" in stderr


def test_a_sigterm_right_after_bind_exits_zero_and_removes_the_socket() -> None:
    with tempfile.TemporaryDirectory(prefix="lxgap-", dir="/tmp") as directory:
        home = Path(directory) / "home"
        home.mkdir(mode=0o700)
        socket_path = Path(directory) / "private" / "pty.sock"
        done = subprocess.run(
            [sys.executable, "-c", _STOPPED_RIGHT_AFTER_BIND, str(socket_path)],
            env={**os.environ, "HOME": str(home), "LUX_PTY_NO_MENU": "1"},
            capture_output=True,
            timeout=30,
            check=False,
        )
        stderr = done.stderr.decode("utf-8", "replace")
        assert done.returncode == 0, f"stderr:\n{stderr}"
        assert not socket_path.exists(), "the daemon left its socket behind"
