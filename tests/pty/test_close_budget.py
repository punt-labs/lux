"""Shutdown ends within its budget even when a group's leader never shows an exit."""

from __future__ import annotations

import signal
from typing import Self
from unittest.mock import patch

from punt_lux.pty.process_retirement import ProcessRetirement
from punt_lux.pty.terminal_child import TerminalChild
from tests.pty.waited_time import WaitedTime

# One budget for the whole of shutdown, and the one short sleep that crosses its end.
_BUDGET_S = ProcessRetirement.BUDGET_S + 0.02


class _ChildPort:
    """A process port over a real TerminalChild, whose group refuses every signal."""

    _child: TerminalChild

    def __new__(cls, pid: int) -> Self:
        self = super().__new__(cls)
        self._child = TerminalChild(pid)
        return self

    @property
    def pid(self) -> int:
        return self._child.pid

    def close(self, *, until: float | None = None) -> bool:
        return self._child.stop(until=until)


def test_close_finishes_within_its_budget_for_groups_that_never_show_an_exit() -> None:
    retirement = ProcessRetirement()
    for number in range(3):
        retirement.add(f"shell{number}", _ChildPort(900 + number))  # type: ignore[arg-type]  # port over a real child
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=None),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
        WaitedTime.measured() as clock,
    ):
        failures = retirement.close()
    assert failures  # the groups could not be ended, and say so
    assert clock.waited <= _BUDGET_S  # not a 1 s wait for each group first


def _refuse_sigkill(_pgid: int, sig: int) -> None:
    if sig == signal.SIGKILL:
        raise PermissionError


def test_close_finishes_within_its_budget_when_only_sigkill_is_refused() -> None:
    retirement = ProcessRetirement()
    for number in range(3):
        retirement.add(f"shell{number}", _ChildPort(920 + number))  # type: ignore[arg-type]  # port over a real child
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=None),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=_refuse_sigkill),
        WaitedTime.measured() as clock,
    ):
        failures = retirement.close()
    assert failures
    assert clock.waited <= _BUDGET_S  # the SIGKILL wait keeps the deadline too
