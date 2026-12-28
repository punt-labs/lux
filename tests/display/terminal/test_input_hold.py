"""A terminal pause's state, apart from the keys that only imgui reports.

The keyboard paths are driven through real ImGui in
``tests/display/test_lost_terminal_real_imgui.py``.
"""

from __future__ import annotations

from punt_lux.display.terminal.input_hold import InputHold


def test_nothing_is_held_until_something_is_lost() -> None:
    hold = InputHold()

    assert not hold.is_held

    hold.lose()

    assert hold.is_held


def test_each_pause_is_its_own() -> None:
    lost, other = InputHold(), InputHold()

    lost.lose()

    assert not other.is_held


def test_a_pause_keeps_why_it_began() -> None:
    restarted, lost = InputHold(), InputHold()

    restarted.restart()
    restarted.lose()
    lost.lose()
    lost.restart()

    assert restarted.is_restarted
    assert not lost.is_restarted
