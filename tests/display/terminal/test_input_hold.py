"""A terminal pause's state, apart from the keys that only imgui reports.

The keyboard paths are driven through real ImGui in
``tests/display/test_lost_terminal_real_imgui.py``.
"""

from __future__ import annotations

from punt_lux.display.terminal.input_hold import InputHold
from punt_lux.display.terminal.pause_line import PauseLine
from punt_lux.display.theme.worn_palette import WornPalette


def test_nothing_is_held_until_something_is_lost() -> None:
    hold = InputHold()

    assert not hold.is_held

    hold.lose()

    assert hold.is_held


def test_each_pause_is_its_own() -> None:
    lost, other = InputHold(), InputHold()

    lost.lose()

    assert not other.is_held


def test_typing_at_a_terminal_that_is_not_paused_changes_no_later_pause() -> None:
    hold = InputHold()

    hold.typed_at()
    hold.lose()

    assert hold.line == PauseLine.at_rest(WornPalette.current())


def test_a_pause_typed_at_stays_so_when_more_is_lost() -> None:
    hold = InputHold()
    hold.lose()

    hold.typed_at()
    hold.lose()

    assert hold.line == PauseLine.after_typing(WornPalette.current())
