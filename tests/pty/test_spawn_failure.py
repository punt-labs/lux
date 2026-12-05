"""A process left behind carries the pid that may still be running."""

from __future__ import annotations

from punt_lux.pty.spawn_failure import ProcessLeftBehindError
from tests.pty.fake_process import FakeProcess


def test_the_pid_is_the_first_argument() -> None:
    error = ProcessLeftBehindError(4242, "cleanup timed out", FakeProcess(pid=4242))
    assert error.pid == 4242
