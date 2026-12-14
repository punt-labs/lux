"""The ``daemon`` fixture yields a daemon that is already listening."""

from __future__ import annotations

import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.pty.daemon_readiness import DaemonLogs

pytestmark = pytest.mark.integration

# A daemon that binds, then takes 0.5 s to listen, as one starved of CPU can.
_SLOW_TO_LISTEN = """
import socket, sys, time
server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
server.bind(sys.argv[1])
time.sleep(0.5)
server.listen(1)
print("ready", flush=True)
time.sleep(30)
"""

_SILENT = "import time; time.sleep(30)"
_DIED_BEFORE_READY = "import sys; sys.stderr.write('boom\\n'); sys.exit(3)"


def _start(code: str, logs: DaemonLogs, *args: str) -> subprocess.Popen[bytes]:
    with logs.out_path.open("wb") as out, logs.err_path.open("wb") as err:
        return subprocess.Popen(
            [sys.executable, "-c", code, *args], stdout=out, stderr=err
        )


def _dial(path: Path) -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(2)
        probe.connect(str(path))


@pytest.fixture
def slow_daemon() -> Iterator[tuple[subprocess.Popen[bytes], DaemonLogs, Path]]:
    with tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as directory:
        path = Path(directory) / "slow.sock"
        logs = DaemonLogs(Path(directory))
        process = _start(_SLOW_TO_LISTEN, logs, str(path))
        try:
            yield process, logs, path
        finally:
            process.kill()
            process.wait(timeout=5)


def test_the_daemon_accepts_a_connection_the_moment_the_fixture_yields(
    daemon: Path,
) -> None:
    _dial(daemon)


def test_the_socket_file_alone_does_not_mean_the_daemon_listens(
    slow_daemon: tuple[subprocess.Popen[bytes], DaemonLogs, Path],
) -> None:
    """The wait the fixture used to make: the file exists, the dial is refused."""
    _process, _logs, path = slow_daemon
    while not path.exists():
        time.sleep(0.005)
    with pytest.raises(ConnectionRefusedError):
        _dial(path)


def test_the_ready_line_means_the_daemon_listens(
    slow_daemon: tuple[subprocess.Popen[bytes], DaemonLogs, Path],
) -> None:
    process, logs, path = slow_daemon
    logs.wait_ready(process)
    _dial(path)


def test_a_daemon_that_dies_before_ready_reports_how_and_its_stderr(
    tmp_path: Path,
) -> None:
    logs = DaemonLogs(tmp_path)
    process = _start(_DIED_BEFORE_READY, logs)
    with pytest.raises(AssertionError, match=r"(?s)exited with 3.*first line ''.*boom"):
        logs.wait_ready(process)


def test_a_daemon_that_stays_silent_is_reported_hung_and_killed(
    tmp_path: Path,
) -> None:
    logs = DaemonLogs(tmp_path)
    process = _start(_SILENT, logs)
    with pytest.raises(AssertionError, match="hung during startup"):
        logs.wait_ready(process, timeout_s=0.3)
    assert process.poll() is not None
