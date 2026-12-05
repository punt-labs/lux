"""Every shutdown signal reaches the group; a routine refusal after exit is quiet."""

from __future__ import annotations

import os
import signal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from punt_lux.pty.leader_status import LeaderStatus
from punt_lux.pty.process_group import ProcessGroup

_EXITED = SimpleNamespace(si_status=0, si_code=os.CLD_EXITED)


def test_a_group_missing_at_sighup_still_gets_sigkill() -> None:
    """ESRCH can precede group creation, so it must not cancel the later SIGKILL."""
    with patch(
        "punt_lux.pty.process_group.os.killpg",
        side_effect=[ProcessLookupError, None],
    ) as killpg:
        group = ProcessGroup(123, LeaderStatus(123))
        group.signal(signal.SIGHUP)
        group.signal(signal.SIGKILL)
    assert [c.args[1] for c in killpg.call_args_list] == [
        signal.SIGHUP,
        signal.SIGKILL,
    ]


def test_a_refused_sighup_after_exit_still_sends_sigkill() -> None:
    """EPERM does not prove the group is empty: a member may become signallable."""
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=_EXITED),
        patch(
            "punt_lux.pty.process_group.os.killpg",
            side_effect=[PermissionError, None],
        ) as killpg,
    ):
        group = ProcessGroup(123, LeaderStatus(123))
        group.signal(signal.SIGHUP)
        group.signal(signal.SIGKILL)
    assert [c.args[1] for c in killpg.call_args_list] == [
        signal.SIGHUP,
        signal.SIGKILL,
    ]


def test_a_refusal_after_exit_logs_at_debug_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=_EXITED),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
        caplog.at_level("DEBUG", logger="punt_lux.pty"),
    ):
        group = ProcessGroup(123, LeaderStatus(123))
        group.signal(signal.SIGHUP)
        group.signal(signal.SIGKILL)
    assert [r.levelname for r in caplog.records] == ["DEBUG", "DEBUG"]
    assert "EPERM" in caplog.text


def test_eperm_while_the_leader_runs_is_raised_every_time() -> None:
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=None),
        patch(
            "punt_lux.pty.process_group.os.killpg", side_effect=PermissionError
        ) as killpg,
    ):
        group = ProcessGroup(123, LeaderStatus(123))
        for sig in (signal.SIGHUP, signal.SIGKILL):
            with pytest.raises(PermissionError):
                group.signal(sig)
    assert killpg.call_count == 2


def test_a_real_exited_shell_group_signals_without_error_or_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """No mocks: a real zombie leader with no other member, as after `exit`.

    macOS refuses the group signal with EPERM; Linux accepts it. Either way
    both shutdown signals complete without raising and nothing is warned.
    """
    pid = os.fork()
    if pid == 0:
        os.setsid()
        os._exit(0)
    try:
        os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
        group = ProcessGroup(pid, LeaderStatus(pid))
        with caplog.at_level("WARNING", logger="punt_lux.pty"):
            group.signal(signal.SIGHUP)
            group.signal(signal.SIGKILL)
        assert caplog.records == []
    finally:
        os.waitpid(pid, 0)


def test_a_refusal_survives_a_leader_exit_that_shows_late_under_load() -> None:
    """The kernel can take far longer than 0.1 s to show a loaded leader's exit.

    EPERM came a few milliseconds before the exit showed on an idle machine; on a
    loaded one it came much earlier than the exit, and the group signal raised.
    """
    sightings = iter([None] * 30 + [_EXITED])  # about 0.3 s of fake clock, then exit

    def waitid(*_args: object) -> SimpleNamespace | None:
        return next(sightings, _EXITED)

    with (
        patch("punt_lux.pty.leader_status.os.waitid", side_effect=waitid),
        patch("punt_lux.pty.process_group.time.sleep"),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
        patch("punt_lux.pty.process_group.time.monotonic", new=_clock(step=0.01)),
    ):
        ProcessGroup(123, LeaderStatus(123)).signal(signal.SIGHUP)


def _clock(step: float) -> object:
    now = 0.0

    def tick() -> float:
        nonlocal now
        now += step
        return now

    return tick


def test_a_wait_that_timed_out_is_not_paid_again_by_the_next_signal() -> None:
    """A stuck leader must not cost the daemon a full wait on every tick."""
    sleeps: list[float] = []
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=None),
        patch("punt_lux.pty.process_group.time.sleep", side_effect=sleeps.append),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
        patch("punt_lux.pty.process_group.time.monotonic", new=_clock(step=0.05)),
    ):
        group = ProcessGroup(123, LeaderStatus(123))
        with pytest.raises(PermissionError):
            group.signal(signal.SIGHUP)
        waited = len(sleeps)
        with pytest.raises(PermissionError):
            group.signal(signal.SIGKILL)
    assert waited > 0
    assert len(sleeps) == waited  # the second signal did not wait
