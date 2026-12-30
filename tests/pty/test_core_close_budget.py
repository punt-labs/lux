"""SessionCore.close keeps all of shutdown inside one budget, kills included."""

from __future__ import annotations

import signal
from unittest.mock import patch

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.process_port import ProcessPort
from punt_lux.pty.process_retirement import ProcessRetirement
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.pty.terminal_child import TerminalChild
from punt_lux.wire.stream.new_request import NewRequest
from tests.pty.fake_process import FakeProcess
from tests.pty.waited_time import WaitedTime

# One budget for the whole of shutdown, and the one short sleep that crosses its end.
_BUDGET_S = ProcessRetirement.BUDGET_S + 0.02


class StuckGroupProcess(FakeProcess):
    """A process whose group refuses every signal and whose leader never exits."""

    def close(self, *, until: float | None = None) -> bool:
        if not hasattr(self, "_child"):
            self._child = TerminalChild(self.pid)
        return self._child.stop(until=until)


def test_close_stays_inside_one_budget_with_stuck_groups_in_live_sessions() -> None:
    pids = iter(range(900, 910))

    def start(_spec: SessionSpec) -> ProcessPort:
        return StuckGroupProcess(pid=next(pids))

    core = SessionCore(start)
    for number in range(3):
        core.create(NewRequest(1, f"s{number}"))
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=None),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=PermissionError),
        WaitedTime.measured() as clock,
        pytest.raises(ExceptionGroup),
    ):
        core.close()
    assert clock.waited <= _BUDGET_S  # not a 1 s wait for each live group


def test_close_stays_inside_one_budget_when_only_sigkill_is_refused() -> None:
    pids = iter(range(930, 940))

    def start(_spec: SessionSpec) -> ProcessPort:
        return StuckGroupProcess(pid=next(pids))

    def refuse_sigkill(_pgid: int, sig: int) -> None:
        if sig == signal.SIGKILL:
            raise PermissionError

    core = SessionCore(start)
    for number in range(3):
        core.create(NewRequest(1, f"s{number}"))
    with (
        patch("punt_lux.pty.leader_status.os.waitid", return_value=None),
        patch("punt_lux.pty.process_group.os.killpg", side_effect=refuse_sigkill),
        WaitedTime.measured() as clock,
        pytest.raises(ExceptionGroup),
    ):
        core.close()
    assert clock.waited <= _BUDGET_S
