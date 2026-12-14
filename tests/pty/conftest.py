"""Independent daemon fixture with bounded startup and teardown."""

from __future__ import annotations

import os
import select
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.pty.launchers import ENVIRONMENT_KEY, Launch, LauncherTable


@pytest.fixture(autouse=True)
def no_normal_hub_menu(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test owners never register callbacks with the operator's normal Hub."""
    monkeypatch.setenv("LUX_PTY_NO_MENU", "1")


@pytest.fixture(autouse=True)
def no_leaked_terminal_markers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Undo what PtyServer exports, so no later test sees a daemon's markers."""
    for name in ("LUX_PTY_SOCKET", "LUX_IN_TERMINAL"):
        monkeypatch.setenv(name, "")  # records the original, so undo restores it
        monkeypatch.delenv(name)  # absent while the test runs


@pytest.fixture
def daemon() -> Iterator[Path]:
    temporary = tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp")
    path = Path(temporary.name) / "private" / "pty.sock"
    environment = dict(os.environ)
    environment[ENVIRONMENT_KEY] = str(Path(temporary.name) / "launchers.json")
    environment["PYTHONPATH"] = str(Path(__file__).parents[2])
    process = subprocess.Popen(
        [sys.executable, "-m", "tests.pty.launcher_daemon", "--socket", str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=environment,
    )
    try:
        assert process.stdout is not None
        # bind() creates the socket file before listen(), so the file proves nothing.
        ready, _, _ = select.select([process.stdout], [], [], 10)
        assert ready, "daemon did not report ready"
        assert process.stdout.readline() == b"ready\n", "daemon exited during startup"
        yield path
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            outlived = True
            process.send_signal(signal.SIGUSR1)  # the daemon dumps its stacks
            time.sleep(0.5)
            process.kill()
            process.wait(timeout=5)
        else:
            outlived = False
        assert process.stdout is not None
        assert process.stderr is not None
        errors = process.stderr.read().decode("utf-8", "replace")
        process.stderr.close()
        process.stdout.close()
        assert not outlived, f"daemon outlived SIGTERM by 5 s; its stacks:\n{errors}"
        assert process.returncode == 0, errors
        assert not path.exists(), "daemon left its endpoint behind"
        temporary.cleanup()


@pytest.fixture
def launch(daemon: Path) -> Launch:
    """Start listed programs as sessions on the ``daemon`` fixture's daemon."""
    return Launch(daemon, LauncherTable(daemon.parent.parent / "launchers.json"))
