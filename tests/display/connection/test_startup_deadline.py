"""StartupDeadline: a Display whose window never opens ends itself."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Self

import pytest

from punt_lux.display.connection.owned_files import OwnedFiles
from punt_lux.display.connection.startup_deadline import StartupDeadline

_CHILD_EXPIRES = """
import os, sys, time
from pathlib import Path
from punt_lux.display.connection.owned_files import OwnedFiles
from punt_lux.display.connection.startup_deadline import StartupDeadline

sock, pid, seconds = Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3])
pid.write_text(str(os.getpid()))
files = OwnedFiles(socket_path=sock, pid_path=pid)
deadline = StartupDeadline(seconds=seconds, files=files)
print(time.monotonic(), flush=True)
deadline.arm()
time.sleep(30)  # the main thread is stuck where the window should open
"""

_CHILD_DISARMED = """
import sys, threading, time
from pathlib import Path
from punt_lux.display.connection.owned_files import OwnedFiles
from punt_lux.display.connection.startup_deadline import StartupDeadline

sock, pid, seconds = Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3])
files = OwnedFiles(socket_path=sock, pid_path=pid)
deadline = StartupDeadline(seconds=seconds, files=files)
deadline.arm()
time.sleep(seconds * 0.8)  # the window opens just before the deadline
deadline.disarm()
time.sleep(seconds * 2)
print("alive")
"""


class _Exits:
    _codes: list[int]
    _fired: threading.Event
    __slots__ = ("_codes", "_fired")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._codes = []
        self._fired = threading.Event()
        return self

    @property
    def codes(self) -> list[int]:
        return list(self._codes)

    def wait(self, timeout: float) -> bool:
        return self._fired.wait(timeout)

    def __call__(self, code: int) -> None:
        self._codes.append(code)
        self._fired.set()


class _LateDisarm(threading.Event):
    """An event whose wait times out although it is set by the time it is read."""

    def wait(self, timeout: float | None = None) -> bool:
        self.set()
        return False


class _Files:
    _dir: Path
    _server: socket.socket
    __slots__ = ("_dir", "_server")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._dir = Path(tempfile.mkdtemp(prefix="lux-"))
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(self.socket_path))
        self.pid_path.write_text(str(os.getpid()))
        return self

    @property
    def socket_path(self) -> Path:
        return self._dir / "d.sock"

    @property
    def pid_path(self) -> Path:
        return self._dir / "d.pid"

    def rebind(self) -> None:
        """Replace the socket at the path with another process's, as a successor."""
        self.socket_path.rename(self._dir / "old.sock")
        other = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        other.bind(str(self.socket_path))
        self._server.close()
        self._server = other

    def close(self) -> None:
        self._server.close()
        for child in self._dir.iterdir():
            child.unlink()
        self._dir.rmdir()


@pytest.fixture
def files() -> Iterator[_Files]:
    made = _Files()
    yield made
    made.close()


def _deadline(files: _Files, exits: _Exits, seconds: float = 0.1) -> StartupDeadline:
    return StartupDeadline(
        seconds=seconds,
        files=OwnedFiles(socket_path=files.socket_path, pid_path=files.pid_path),
        exit_process=exits,
    )


class TestExpiry:
    def test_it_exits_with_status_one_when_never_disarmed(self, files: _Files) -> None:
        exits = _Exits()
        _deadline(files, exits).arm()
        assert exits.wait(3.0)
        assert exits.codes == [1]

    def test_it_removes_the_pid_file_and_socket_it_owns(self, files: _Files) -> None:
        exits = _Exits()
        _deadline(files, exits).arm()
        exits.wait(3.0)
        assert (files.pid_path.exists(), files.socket_path.exists()) == (False, False)

    def test_it_leaves_a_pid_file_another_process_owns(self, files: _Files) -> None:
        files.pid_path.write_text(str(os.getpid() + 1))
        exits = _Exits()
        _deadline(files, exits).arm()
        exits.wait(3.0)
        assert files.pid_path.exists()

    def test_it_leaves_a_socket_a_successor_bound(self, files: _Files) -> None:
        exits = _Exits()
        deadline = _deadline(files, exits, seconds=0.3)
        deadline.arm()
        files.rebind()
        exits.wait(3.0)
        assert files.socket_path.exists()

    def test_it_survives_a_missing_pid_file(self, files: _Files) -> None:
        files.pid_path.unlink()
        exits = _Exits()
        _deadline(files, exits).arm()
        assert exits.wait(3.0)


class TestDisarm:
    def test_a_disarmed_deadline_never_exits(self, files: _Files) -> None:
        exits = _Exits()
        deadline = _deadline(files, exits, seconds=0.2)
        deadline.arm()
        deadline.disarm()
        deadline.join(2.0)
        assert exits.codes == []

    def test_a_disarmed_deadline_leaves_the_files(self, files: _Files) -> None:
        exits = _Exits()
        deadline = _deadline(files, exits, seconds=0.2)
        deadline.arm()
        deadline.disarm()
        deadline.join(2.0)
        assert (files.pid_path.exists(), files.socket_path.exists()) == (True, True)

    def test_a_disarm_landing_after_the_wait_times_out_is_still_honoured(
        self, files: _Files
    ) -> None:
        exits = _Exits()
        deadline = StartupDeadline(
            seconds=0.05,
            files=OwnedFiles(socket_path=files.socket_path, pid_path=files.pid_path),
            exit_process=exits,
            event_factory=_LateDisarm,
        )
        deadline.arm()
        deadline.join(2.0)
        assert exits.codes == []

    def test_it_reports_being_disarmed(self, files: _Files) -> None:
        deadline = _deadline(files, _Exits(), seconds=5.0)
        deadline.arm()
        deadline.disarm()
        assert deadline.is_disarmed


class TestRealExit:
    """The timer calls ``os._exit`` itself, so it is proven in a child process."""

    def _run(self, files: _Files, script: str, seconds: float) -> tuple[int, str]:
        done = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(files.socket_path),
                str(files.pid_path),
                str(seconds),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        )
        return done.returncode, done.stdout

    def test_a_blocked_main_thread_is_exited_with_status_one(
        self, files: _Files
    ) -> None:
        seconds = 0.5
        code, armed = self._run(files, _CHILD_EXPIRES, seconds)
        exited = time.monotonic()
        assert (code, files.pid_path.exists(), files.socket_path.exists()) == (
            1,
            False,
            False,
        )
        # Count only time since arming, not interpreter startup or imports.
        # The outer subprocess timeout still bounds the whole operation.
        assert seconds <= exited - float(armed) < 10.0

    def test_a_deadline_met_in_time_does_not_exit_the_process(
        self, files: _Files
    ) -> None:
        code, out = self._run(files, _CHILD_DISARMED, 1.0)
        assert (code, out.strip()) == (0, "alive")
