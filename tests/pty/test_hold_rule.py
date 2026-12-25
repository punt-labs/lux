"""Which endings are held, and when the daemon decides."""

from __future__ import annotations

import signal
from unittest.mock import patch

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.hold_rule import HoldRule
from punt_lux.pty.program_exit import ProgramExit
from punt_lux.pty.session_lifecycle import SessionLifecycle
from punt_lux.pty.session_state import SessionState
from tests.pty.fake_process import FakeProcess


@pytest.mark.parametrize(
    ("command", "status", "alive_s", "held"),
    [
        ("htop", 1, 60.0, True),
        ("htop", -signal.SIGKILL, 60.0, True),
        ("htop", 0, 4.9, True),
        ("htop", 0, 5.0, False),
        ("htop", -signal.SIGINT, 1.0, False),
        ("htop", 130, 1.0, False),
        ("", 127, 1.0, False),
    ],
    ids=["failed", "killed", "quick", "clean", "ctrl-c", "pipeline", "shell"],
)
def test_the_rule(command: str, status: int, alive_s: float, held: bool) -> None:
    assert HoldRule(command).holds(status, alive_s) is held


def _exit_of(process: FakeProcess) -> tuple[ProgramExit, SessionLifecycle]:
    lifecycle = SessionLifecycle("t0.1", process)
    return ProgramExit(process, lifecycle, HoldRule("htop")), lifecycle


def test_nothing_is_decided_or_signalled_until_the_status_arrives() -> None:
    process = FakeProcess(alive=False)
    program, lifecycle = _exit_of(process)

    assert program.notice() == b""
    assert lifecycle.state is SessionState.RUNNING
    assert process.close_calls == 0


def test_a_program_that_outlives_its_terminal_is_held_after_a_second() -> None:
    process = FakeProcess(alive=False)
    program, lifecycle = _exit_of(process)

    with patch("punt_lux.pty.program_exit.time.monotonic", side_effect=[50.0, 51.0]):
        assert program.notice() == b""
        notice = program.notice()

    assert b"[process exited]" in notice
    assert lifecycle.state is SessionState.HELD


def test_a_death_by_signal_reads_as_a_shell_reports_it() -> None:
    process = FakeProcess()
    program, _lifecycle = _exit_of(process)
    process.exit(-signal.SIGKILL)

    assert b"[process exited: status 137]" in program.notice()
