"""Tests for FrameIntake: terminal arrivals reach the pool, the rest the applier."""

from __future__ import annotations

from unittest.mock import MagicMock

from punt_lux.display.connection.arrivals import (
    ClientIdentified,
    ConnectionsFailed,
)
from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.link_arrivals import (
    HubTerminalArrival,
    TerminalFrames,
    TerminalUp,
)
from punt_lux.display.frame_intake import FrameIntake
from tests.display.connection.connection_harness import HUB


def _intake() -> tuple[FrameIntake, MagicMock, MagicMock]:
    arrivals, terminals = MagicMock(), MagicMock()
    intake = FrameIntake(
        handoff=MagicMock(),
        arrivals=arrivals,
        terminals=terminals,
        lifecycle=MagicMock(),
    )
    return intake, arrivals, terminals


def test_terminal_arrivals_go_to_the_terminal_pool() -> None:
    intake, arrivals, terminals = _intake()
    up = HubTerminalArrival(HUB, TerminalUp(1))
    frames = HubTerminalArrival(HUB, TerminalFrames(1, ()))
    intake.apply(up)
    intake.apply(frames)
    assert [c.args[0] for c in terminals.apply.call_args_list] == [up, frames]
    arrivals.apply.assert_not_called()


def test_other_arrivals_go_to_the_applier() -> None:
    intake, arrivals, terminals = _intake()
    failed = ConnectionsFailed(error=OSError("boom"))
    intake.apply(failed)
    arrivals.apply.assert_called_once_with(failed)
    terminals.apply.assert_not_called()


def test_the_terminals_learn_each_identified_hubs_instance() -> None:
    intake, arrivals, terminals = _intake()
    identified = ClientIdentified(ClientGeneration(1), HUB, "here-id")
    intake.apply(identified)
    terminals.identified.assert_called_once_with(HUB, "here-id")
    arrivals.apply.assert_called_once_with(identified)
