"""A program in a Lux terminal starts with the signals Python ignores restored."""

from __future__ import annotations

import os
import signal

import pytest

from punt_lux.pty.pty_spawn import PtySpawn


@pytest.mark.parametrize("name", ["PIPE", "XFSZ"])
def test_a_started_program_is_ended_by_the_signal(name: str) -> None:
    # A shell cannot restore a signal that was ignored when it started, so it
    # survives its own kill only if the ignoring reached it.
    number = signal.Signals[f"SIG{name}"]
    previous = signal.signal(number, signal.SIG_IGN)
    try:
        child, fd = PtySpawn.start(["/bin/sh", "-c", f"kill -{name} $$"])
    finally:
        signal.signal(number, previous)
    try:
        _, status = os.waitpid(child.pid, 0)
    finally:
        os.close(fd)

    assert os.waitstatus_to_exitcode(status) == -number
