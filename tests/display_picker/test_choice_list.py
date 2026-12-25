"""A selection that survives its rows changing."""

from __future__ import annotations

import pytest

from punt_lux.display.picker.choice_list import ChoiceList


def _list(*keys: str, index: int = 0) -> ChoiceList:
    choices = ChoiceList()
    choices.reset(keys, index)
    return choices


def test_moving_stops_at_either_end() -> None:
    choices = _list("a", "b")
    choices.move(-1)
    assert choices.selected == "a"
    choices.move(5)
    assert choices.selected == "b"


def test_the_selected_row_is_kept_when_rows_arrive_above_it() -> None:
    choices = _list("a", "b", index=1)
    choices.follow(("new", "a", "b"))
    assert choices.selected == "b"


def test_a_vanished_row_leaves_nothing_selected_until_it_returns() -> None:
    choices = _list("a", "b", "c", index=1)

    choices.follow(("a", "c"))
    assert choices.index is None
    choices.move(0)
    assert choices.index is None

    choices.follow(("a", "c", "b"))
    assert choices.selected == "b"


@pytest.mark.parametrize(("step", "now"), [(1, "a"), (-1, "c")])
def test_a_step_from_nothing_selects_an_end(step: int, now: str) -> None:
    choices = _list("a", "b", "c", index=1)
    choices.follow(("a", "c"))

    choices.move(step)

    assert choices.selected == now


def test_no_rows_has_no_selection() -> None:
    choices = _list("a")
    choices.follow(())
    assert choices.index is None
    with pytest.raises(LookupError):
        _ = choices.selected
