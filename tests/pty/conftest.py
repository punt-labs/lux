"""Independent daemon fixture with bounded startup and teardown."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests.pty.daemon_readiness import DaemonLogs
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
    try:
        with running_daemon(Path(temporary.name)) as path:
            yield path
    finally:
        temporary.cleanup()  # whatever failed above, nothing leaks under /tmp


@contextmanager
def running_daemon(root: Path) -> Generator[Path]:
    """Run one daemon whose socket and home are under ``root``; yield the socket."""
    path = root / "private" / "pty.sock"
    logs = DaemonLogs(root)
    environment = dict(os.environ)
    environment[ENVIRONMENT_KEY] = str(root / "launchers.json")
    environment["PYTHONPATH"] = str(Path(__file__).parents[2])
    # The daemon reads terminals.toml under HOME: never the developer's own.
    environment["HOME"] = str(root / "home")
    with logs.out_path.open("wb") as out, logs.err_path.open("wb") as err:
        process = subprocess.Popen(
            [sys.executable, "-m", "tests.pty.launcher_daemon", "--socket", str(path)],
            stdout=out,
            stderr=err,
            env=environment,
        )
    logs.wait_ready(process)  # a daemon that never started is already dead
    try:
        yield path
    finally:
        _stop(process, logs)
        assert not path.exists(), "daemon left its endpoint behind"


def _stop(process: subprocess.Popen[bytes], logs: DaemonLogs) -> None:
    """SIGTERM the daemon and require a clean exit; a hung one explains itself."""
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.send_signal(signal.SIGUSR1)  # faulthandler dumps every stack
        time.sleep(0.5)
        masks = DaemonLogs.signal_masks(process.pid)
        process.kill()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pytest.fail(f"daemon survived SIGKILL; stderr:\n{logs.stderr}")
        dump = logs.stderr
        assert "Thread 0x" in dump or "Current thread" in dump, (
            f"daemon outlived SIGTERM by 5 s and wrote no stack dump; {masks}; "
            f"stderr:\n{dump}"
        )
        pytest.fail(f"daemon outlived SIGTERM by 5 s; {masks}; its stacks:\n{dump}")
    assert process.returncode == 0, logs.stderr


@pytest.fixture
def terminals_file(daemon: Path) -> Path:
    """Where the ``daemon`` fixture's daemon looks for its launchers."""
    path = daemon.parent.parent / "home" / ".punt-labs" / "lux" / "terminals.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture
def launch(daemon: Path) -> Launch:
    """Start listed programs as sessions on the ``daemon`` fixture's daemon."""
    return Launch(daemon, LauncherTable(daemon.parent.parent / "launchers.json"))
