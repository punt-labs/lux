"""Which endings are held, and when the daemon decides."""

from __future__ import annotations

import signal
from unittest.mock import patch

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.hold_rule import HoldRule
from punt_lux.pty.program_exit import ProgramExit
from punt_lux.pty.record_fields import RecordFields
from punt_lux.pty.session_lifecycle import SessionLifecycle
from punt_lux.pty.session_state import SessionState
from tests.pty.fake_process import FakeProcess


@pytest.mark.parametrize(
    ("command", "status", "held"),
    [
        ("htop", 1, True),
        ("htop", -signal.SIGKILL, True),
        ("htop", 0, False),
        ("htop", -signal.SIGINT, False),
        ("htop", 130, False),
        ("", 127, False),
    ],
    ids=["failed", "killed", "clean", "ctrl-c", "pipeline", "shell"],
)
def test_the_rule(command: str, status: int, held: bool) -> None:
    assert HoldRule(command).holds(status) is held


def test_a_program_that_never_started_is_held_whatever_its_status() -> None:
    assert HoldRule("").holds(0, never_started=True)


@pytest.mark.parametrize("ran_s", [0.0, 60.0], ids=["at-once", "after-a-minute"])
@pytest.mark.parametrize(
    ("status", "state"),
    [(0, SessionState.EXITED), (1, SessionState.HELD)],
    ids=["succeeded", "failed"],
)
def test_a_launched_program_is_kept_only_when_it_fails(
    ran_s: float, status: int, state: SessionState
) -> None:
    clock = "punt_lux.pty.program_exit.time.monotonic"
    process = FakeProcess()
    with patch(clock, return_value=100.0):
        program, lifecycle = _exit_of(process)
    process.exit(status)

    with patch(clock, return_value=100.0 + ran_s):
        program.notice()

    assert lifecycle.state is state


def test_times_an_older_daemon_handed_over_are_taken_back() -> None:
    # An older daemon also records when the program started; it is ignored.
    program, _lifecycle = _exit_of(FakeProcess())
    times = {"started": 12.0, "closed_at": 34.0, "status_at": 56.0}

    program.resume(RecordFields(times))

    assert program.record() == {"closed_at": 34.0, "status_at": 56.0}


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
