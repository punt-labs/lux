"""Real programs whose endings the terminal alone does not show."""

from __future__ import annotations

import contextlib
import os
import re
import signal
import sys
import time

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.holder import PtyHolder
from punt_lux.pty.launcher import Launcher
from punt_lux.pty.program_watch import ProgramWatch
from punt_lux.pty.session import TerminalSession
from punt_lux.pty.session_name import SessionName
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.terminal.snapshot import restore_binary
from punt_lux.wire.stream.new_request import NewRequest

# Job control gives the job its own process group, as an interactive shell does.
LEAVE_A_JOB = "set -m; sleep 30 & echo job=$!; "


def _run(argv: list[str], command: str) -> tuple[str, str]:
    """Run ``argv`` as a session until it stops running; return state and screen."""
    launcher = Launcher("Tool", command) if command else Launcher.SHELL
    spec = SessionSpec("t0.1", NewRequest(1, "", launcher=launcher.name), launcher)
    process = PtyHolder(argv)
    session = TerminalSession(spec, process, ProgramWatch(process, SessionName("Tool")))
    screen = ""
    try:
        deadline = time.monotonic() + 8
        while session.running and time.monotonic() < deadline:
            session.pump()
            time.sleep(0.01)
        screen = restore_binary(session.capture().data).text()
        return str(session.describe()["state"]), screen
    finally:
        session.close()
        for pid in re.findall(r"job=(\d+)", screen):
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(pid), signal.SIGKILL)
        deadline = time.monotonic() + 5
        while not process.reap() and time.monotonic() < deadline:
            time.sleep(0.01)


def test_a_failed_program_that_left_a_job_is_held_with_its_status() -> None:
    script = LEAVE_A_JOB + "echo failed; exit 3"

    state, screen = _run(["/bin/bash", "-c", script], script)

    assert state == "held"
    assert screen.index("failed") < screen.index("[process exited: status 3]")


@pytest.mark.parametrize(
    ("script", "state"),
    [("echo done", "exited"), ("echo broke; exit 1", "held")],
    ids=["exit-0", "exit-1"],
)
def test_a_launched_program_that_ends_at_once(script: str, state: str) -> None:
    assert _run(["/bin/sh", "-c", script], script)[0] == state


def test_a_shell_that_left_a_job_exits() -> None:
    state, _ = _run(["/bin/bash", "-c", LEAVE_A_JOB + "exit 0"], "")

    assert state == "exited"


@pytest.mark.skipif(
    sys.platform == "darwin",
    reason="macOS revokes the terminal when its session leader, the program, exits:"
    " a later write gets EIO, so no late output exists for Lux to read",
)
def test_output_just_after_the_program_ends_is_shown_before_the_exit_line() -> None:
    script = "set -m; (sleep 0.3; echo late) & exit 3"

    _, screen = _run(["/bin/bash", "-c", script], script)

    assert screen.index("late") < screen.index("[process exited: status 3]")


def test_a_shell_that_cannot_be_run_is_held_and_says_why() -> None:
    state, screen = _run(["/nonexistent/fish", "-l"], "")

    assert state == "held"
    assert "exec failed" in screen
    assert "[process exited: status 127]" in screen
