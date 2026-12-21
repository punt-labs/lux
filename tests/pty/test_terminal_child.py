"""Group signalling and nonblocking reaping use a grace deadline without PID reuse."""

from __future__ import annotations

import os
import signal
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from punt_lux.pty.child import ChildLifetime
from punt_lux.pty.terminal_child import TerminalChild


def test_stop_signals_group_once_then_reaps_after_grace_without_sleeping() -> None:
    with (
        patch("punt_lux.pty.terminal_child.time.monotonic", return_value=10.0) as clock,
        patch(
            "punt_lux.pty.terminal_child.time.sleep",
            side_effect=AssertionError("blocking"),
        ),
        patch("punt_lux.pty.process_group.os.killpg") as killpg,
        patch(
            "punt_lux.pty.process_group.os.kill",
            side_effect=AssertionError("PID signal"),
        ),
        patch(
            "punt_lux.pty.leader_status.os.waitpid",
            return_value=(123, signal.SIGKILL),
        ) as wait,
    ):
        child = TerminalChild(123)
        child.stop()
        child.stop()
        assert not child.poll()
        killpg.assert_called_once_with(123, signal.SIGHUP)
        wait.assert_not_called()
        clock.return_value = 10.31
        assert child.poll()
        killpg.assert_called_with(123, signal.SIGKILL)
        wait.assert_called_once_with(123, os.WNOHANG)
        assert child.exit_code == -signal.SIGKILL
        child.stop()
        assert child.poll()
        assert killpg.call_count == 2


def test_exited_leader_stays_unreaped_until_descendants_are_signalled() -> None:
    status = SimpleNamespace(si_status=7, si_code=os.CLD_EXITED)
    with (
        patch("punt_lux.pty.terminal_child.time.monotonic", return_value=10.0) as clock,
        patch("punt_lux.pty.leader_status.os.waitid", return_value=status) as peek,
        patch(
            "punt_lux.pty.leader_status.os.waitpid", return_value=(123, 7 << 8)
        ) as reap,
        patch("punt_lux.pty.process_group.os.killpg") as killpg,
    ):
        child = TerminalChild(123)
        assert not child.poll()
        peek.assert_called_once_with(
            os.P_PID, 123, os.WEXITED | os.WNOHANG | os.WNOWAIT
        )
        reap.assert_not_called()
        assert child.exit_code == 7
        assert not child.reaped
        clock.return_value = 10.31
        assert child.poll()
        assert [call.args[1] for call in killpg.call_args_list] == [
            signal.SIGHUP,
            signal.SIGKILL,
        ]


def test_missing_group_still_reaps_owned_child() -> None:
    with (
        patch("punt_lux.pty.process_group.os.killpg", side_effect=ProcessLookupError),
        patch("punt_lux.pty.leader_status.os.waitpid", return_value=(123, 0)),
    ):
        child = TerminalChild(123)
        child.stop(grace_s=0)
        assert child.poll()


def test_exited_leader_is_reaped_when_macos_refuses_the_group_signal() -> None:
    """macOS answers killpg with EPERM once the group leader is an unreaped zombie.

    The shell exited (`exit`), so the group has no live member to signal; the
    zombie must still be reaped rather than leaving cleanup pending forever.
    """
    status = SimpleNamespace(si_status=0, si_code=os.CLD_EXITED)
    with (
        patch("punt_lux.pty.terminal_child.time.monotonic", return_value=10.0) as clock,
        patch("punt_lux.pty.leader_status.os.waitid", return_value=status),
        patch("punt_lux.pty.leader_status.os.waitpid", return_value=(123, 0)),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
    ):
        child = TerminalChild(123)
        assert not child.poll()
        clock.return_value = 10.31
        assert child.poll()
        assert child.exit_code == 0


def test_close_reaps_an_exited_shell_even_when_its_exit_was_not_yet_seen() -> None:
    """Retirement calls stop() first, before any poll has recorded the exit.

    The leader is already a zombie, so macOS refuses the group signal with
    EPERM. stop() must ask the kernel whether the leader exited rather than
    trust its cached state, then reap it.
    """
    status = SimpleNamespace(si_status=0, si_code=os.CLD_EXITED)
    with (
        patch("punt_lux.pty.terminal_child.time.monotonic", return_value=10.0) as clock,
        patch("punt_lux.pty.leader_status.os.waitid", return_value=status),
        patch("punt_lux.pty.leader_status.os.waitpid", return_value=(123, 0)),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
    ):
        child = TerminalChild(123)
        assert not child.stop()
        clock.return_value = 10.31
        assert child.poll()
        assert child.reaped


def test_permission_errors_are_not_hidden_while_the_leader_is_alive() -> None:
    with (
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
        patch("punt_lux.pty.leader_status.os.waitid", return_value=None),
        pytest.raises(PermissionError),
    ):
        TerminalChild(123).stop()


@pytest.mark.parametrize("pid", [-1, 0, True])
def test_invalid_pid_is_rejected(pid: int) -> None:
    with pytest.raises(ValueError):
        TerminalChild(pid)


def test_menu_lifetime_still_signals_only_its_owned_pid() -> None:
    with (
        patch("punt_lux.pty.child.os.waitpid", side_effect=[(0, 0), (123, 0)]),
        patch("punt_lux.pty.child.os.kill") as kill,
        patch(
            "punt_lux.pty.child.os.killpg",
            side_effect=AssertionError("menu group signal"),
        ),
    ):
        ChildLifetime(123).stop()
        kill.assert_called_once_with(123, signal.SIGHUP)


def test_exited_leader_left_as_a_real_zombie_is_reaped_without_error() -> None:
    pid = os.fork()
    if pid == 0:
        os.setsid()  # its own group, as the daemon's shell has
        os._exit(0)
    # Wait for the exit without reaping, so the child is a zombie leader.
    os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
    child = TerminalChild(pid)
    child.stop()
    deadline = time.monotonic() + 2
    while not child.poll():
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert child.exit_code == 0


def test_a_tolerated_eperm_is_logged_at_debug(
    caplog: pytest.LogCaptureFixture,
) -> None:
    status = SimpleNamespace(si_status=0, si_code=os.CLD_EXITED)
    with (
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
        patch("punt_lux.pty.leader_status.os.waitid", return_value=status),
        caplog.at_level("DEBUG", logger="punt_lux.pty"),
    ):
        TerminalChild(123).stop()
    assert [r.levelname for r in caplog.records] == ["DEBUG"]
    assert "EPERM" in caplog.text


def test_a_normal_shell_exit_sends_both_signals_and_warns_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """After `exit`, macOS refuses both group signals; that refusal is routine.

    SIGKILL is still sent after the grace period, because a refusal does not
    prove the group is empty, but a routine exit adds no warning.
    """
    status = SimpleNamespace(si_status=0, si_code=os.CLD_EXITED)
    with (
        patch("punt_lux.pty.terminal_child.time.monotonic", return_value=10.0) as clock,
        patch("punt_lux.pty.leader_status.os.waitid", return_value=status),
        patch("punt_lux.pty.leader_status.os.waitpid", return_value=(123, 0)),
        patch(
            "punt_lux.pty.process_group.os.killpg", side_effect=PermissionError
        ) as killpg,
        caplog.at_level("WARNING", logger="punt_lux.pty"),
    ):
        child = TerminalChild(123)
        child.stop()
        clock.return_value = 10.31
        assert child.poll()
    assert [c.args[1] for c in killpg.call_args_list] == [
        signal.SIGHUP,
        signal.SIGKILL,
    ]
    assert caplog.records == []


def test_echild_while_checking_exit_counts_as_reaped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with (
        patch("punt_lux.pty.process_group.os.killpg"),
        patch("punt_lux.pty.leader_status.os.waitpid", side_effect=ChildProcessError),
        patch(
            "punt_lux.pty.terminal_child.time.monotonic", side_effect=[0.0, 1.0, 1.0]
        ),
        caplog.at_level("WARNING", logger="punt_lux.pty"),
    ):
        child = TerminalChild(123)
        child.stop()
        assert child.poll()
    assert "already reaped" in caplog.text


def test_stop_after_the_master_closes_never_raises_on_a_real_shell() -> None:
    """Closing the PTY master hangs the shell up; the group signal races its exit.

    macOS answers killpg with EPERM in the milliseconds between the kernel
    killing the leader and waitid reporting it. No mocks: real fork, real PTY.
    """
    from punt_lux.pty.pty_spawn import PtySpawn

    for _ in range(60):
        child, fd = PtySpawn.start(["/bin/cat"])
        try:
            time.sleep(0.02)
            os.close(fd)  # what PtyHolder.close() does before stop()
            fd = -1
            child.stop()
            deadline = time.monotonic() + 3
            while not child.poll():
                assert time.monotonic() < deadline
                time.sleep(0.005)
            assert child.reaped
        finally:
            if fd >= 0:
                os.close(fd)
            if not child.reaped:
                child.finish()


class _FakeClock:
    """A monotonic clock that only moves when something sleeps on it."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.slept = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.slept += seconds


def test_finish_keeps_its_own_budget_when_the_kernel_refuses_sigkill() -> None:
    """A failed start must not wait past 0.7 s in total, group signals included."""
    from unittest.mock import patch

    def refuse_sigkill(_pgid: int, sig: int) -> None:
        if sig == signal.SIGKILL:
            raise PermissionError

    clock = _FakeClock()
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=None),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=refuse_sigkill),
        patch("punt_lux.pty.terminal_child.time", clock),
        patch("punt_lux.pty.process_group.time", clock),
    ):
        child = TerminalChild(999001)
        with pytest.raises((TimeoutError, PermissionError)):
            child.finish()
    # One poll interval of slack: the loop checks its deadline after each sleep.
    assert clock.slept <= 0.7 + 0.01
