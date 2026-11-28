"""A process left behind carries the pid that may still be running."""

from __future__ import annotations

from punt_lux.pty.spawn_failure import ProcessLeftBehindError


def test_the_pid_is_the_first_argument() -> None:
    error = ProcessLeftBehindError(4242, "cleanup timed out")
    assert error.pid == 4242
    assert "cleanup timed out" in str(error)
