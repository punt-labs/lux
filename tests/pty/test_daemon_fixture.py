"""The ``daemon`` fixture yields a daemon that is already listening."""

from __future__ import annotations

import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Self

import pytest

from tests.pty.daemon_readiness import DaemonLogs

pytestmark = pytest.mark.integration

# A daemon that binds, then waits for the test's release before it listens: the
# gap a CPU-starved daemon has between bind() and listen(), held open for as long
# as the test needs.
_HELD_BEFORE_LISTEN = """
import os, socket, sys, time
server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
server.bind(sys.argv[1])
while not os.path.exists(sys.argv[2]):
    time.sleep(0.005)
server.listen(1)
print("ready", flush=True)
time.sleep(30)
"""

# A stand-in that exits before it binds, as a daemon does when it cannot start.
_EXITS_BEFORE_BIND = "import sys; sys.stderr.write('no socket\\n'); sys.exit(4)"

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


class HeldDaemon:
    """A stand-in daemon that has bound its socket but does not listen yet."""

    _process: subprocess.Popen[bytes]
    _logs: DaemonLogs
    _path: Path
    _release: Path

    def __new__(cls, directory: Path, code: str = _HELD_BEFORE_LISTEN) -> Self:
        self = super().__new__(cls)
        self._path = directory / "held.sock"
        self._release = directory / "release"
        self._logs = DaemonLogs(directory)
        self._process = _start(code, self._logs, str(self._path), str(self._release))
        return self

    @property
    def path(self) -> Path:
        return self._path

    def wait_bound(self, timeout_s: float = 10) -> None:
        """Return once the socket file exists; fail if the daemon cannot get there.

        The release file stays the barrier: the daemon does not listen before the
        test releases it, whatever this wait sees.
        """
        deadline = time.monotonic() + timeout_s
        while not self._path.exists():
            status = self._process.poll()
            if status is not None:
                pytest.fail(
                    f"stand-in daemon exited with {status} before it bound "
                    f"{self._path.name}; stderr:\n{self._logs.stderr}"
                )
            if time.monotonic() >= deadline:
                pytest.fail(
                    f"stand-in daemon did not bind {self._path.name} within "
                    f"{timeout_s} s; stderr:\n{self._logs.stderr}"
                )
            time.sleep(0.005)

    def release(self) -> None:
        self._release.touch()

    def wait_ready(self) -> None:
        self._logs.wait_ready(self._process)

    def kill(self) -> None:
        self._process.kill()
        self._process.wait(timeout=5)


@pytest.fixture
def held_daemon() -> Iterator[HeldDaemon]:
    with tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as directory:
        held = HeldDaemon(Path(directory))
        try:
            yield held
        finally:
            held.kill()


def test_the_daemon_accepts_a_connection_the_moment_the_fixture_yields(
    daemon: Path,
) -> None:
    _dial(daemon)


def test_the_socket_file_alone_does_not_mean_the_daemon_listens(
    held_daemon: HeldDaemon,
) -> None:
    """The wait the fixture used to make: the file exists, the dial is refused."""
    held_daemon.wait_bound()
    with pytest.raises(ConnectionRefusedError):
        _dial(held_daemon.path)  # the daemon is held, not slow: no timing involved


def test_the_ready_line_means_the_daemon_listens(held_daemon: HeldDaemon) -> None:
    held_daemon.release()
    held_daemon.wait_ready()
    _dial(held_daemon.path)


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


def test_a_stand_in_that_exits_before_bind_fails_the_wait_with_its_status(
    tmp_path: Path,
) -> None:
    held = HeldDaemon(tmp_path, _EXITS_BEFORE_BIND)
    try:
        with pytest.raises(
            pytest.fail.Exception, match=r"(?s)exited with 4.*no socket"
        ):
            held.wait_bound()
    finally:
        held.kill()


def test_a_stand_in_that_never_binds_fails_the_wait_at_the_deadline(
    tmp_path: Path,
) -> None:
    held = HeldDaemon(tmp_path, _SILENT)
    try:
        with pytest.raises(pytest.fail.Exception, match=r"did not bind held\.sock"):
            held.wait_bound(timeout_s=0.3)
    finally:
        held.kill()
