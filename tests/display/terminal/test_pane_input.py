"""One pane's gate on input, apart from painting it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.pane_input import PaneInput

if TYPE_CHECKING:
    from pathlib import Path


def test_a_new_terminal_may_send() -> None:
    assert PaneInput(InputPauses(None), "t1.1").admit()


def test_a_link_lost_with_input_unanswered_pauses_every_terminal() -> None:
    pauses = InputPauses(None)
    sender, other = PaneInput(pauses, "t1.1"), PaneInput(pauses, "t1.2")
    assert sender.admit()

    sender.link_lost()

    assert not sender.admit()
    assert not other.admit()


def test_a_link_lost_after_the_output_pauses_nothing() -> None:
    pane = PaneInput(InputPauses(None), "t1.1")
    assert pane.admit()
    pane.answered()

    pane.link_lost()

    assert pane.admit()


def test_an_earlier_displays_terminal_is_paused_alone(tmp_path: Path) -> None:
    record = tmp_path / "shown-terminals.json"
    PaneInput(InputPauses(record), "t1.1").screen_replaced()
    pauses = InputPauses(record)

    assert not PaneInput(pauses, "t1.1").admit()
    assert PaneInput(pauses, "t1.2").admit()
    assert not pauses.shared.is_held
