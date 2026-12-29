"""One pane's gate on input, apart from painting it."""

from __future__ import annotations

from punt_lux.display.terminal.input_pauses import HubInputPauses, InputPauses
from punt_lux.display.terminal.pane_input import PaneInput
from punt_lux.wire.model.identity import HubId

_HUB = HubId("hub.example.com", 1)
_ONE, _TWO = "t1.1", "t1.2"


def test_a_terminal_started_after_the_display_may_send() -> None:
    now = [100.0]
    pane = PaneInput(InputPauses(lambda: now[0]).for_hub(_HUB), _ONE)
    now[0] += 5.0
    pane.asked()

    pane.attached(1.0)

    assert pane.admit()


def test_an_older_terminal_is_paused_alone() -> None:
    pauses = InputPauses().for_hub(_HUB)
    old, new = PaneInput(pauses, _ONE), PaneInput(pauses, _TWO)

    old.attached(3600.0)

    assert not old.admit()
    assert new.admit()


def test_a_link_lost_with_input_unanswered_pauses_every_terminal() -> None:
    pauses = InputPauses().for_hub(_HUB)
    sender, other = PaneInput(pauses, _ONE), PaneInput(pauses, _TWO)
    assert sender.admit()

    sender.link_lost()

    assert not sender.admit()
    assert not other.admit()


def test_a_link_lost_after_the_output_pauses_nothing() -> None:
    pane = PaneInput(HubInputPauses.alone(), _ONE)
    assert pane.admit()
    pane.answered()

    pane.link_lost()

    assert pane.admit()


def test_a_pause_from_lost_input_is_each_terminals_own_to_resume() -> None:
    pauses = InputPauses().for_hub(_HUB)
    sender = PaneInput(pauses, _ONE)
    PaneInput(pauses, _TWO)
    assert sender.admit()

    sender.link_lost()

    assert pauses.hold_for(_ONE) is not pauses.hold_for(_TWO)
    assert pauses.hold_for(_ONE).is_held
    assert pauses.hold_for(_TWO).is_held
    assert PaneInput(pauses, "t1.3").admit()
