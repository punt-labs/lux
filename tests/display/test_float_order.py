"""FloatStack: the order kept, and the rooms.json key that carries it."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.float_stack import FloatStack
from punt_lux.display.float_windows import FloatWindows
from punt_lux.display.settings.rooms_content import RoomsContent
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.replica import Frame

_HUB = HubId.stub()
_ALL = "abcnx"


def _frame(name: str) -> HubScopedKey:
    return HubScopedKey(_HUB, name)


def _places(names: str) -> list[PlaceKey]:
    return [PlaceKey.of(_frame(name)) for name in names]


def _names(order: Sequence[PlaceKey]) -> str:
    named = dict(zip(_places(_ALL), _ALL, strict=True))
    return "".join(named[place] for place in order)


def _stack(kept: str) -> FloatStack:
    stack = FloatStack()
    stack.restore(_places(kept))
    return stack


def test_a_returning_window_takes_its_level_among_those_on_screen() -> None:
    stack = _stack("abc")
    stack.restack(_places("ac"))

    # ImGui puts the window that returned in front.
    assert _names(stack.restack(_places("acb"))) == "abc"


def test_a_window_raised_on_screen_passes_the_ones_that_are_away() -> None:
    stack = _stack("abxc")
    stack.restack(_places("abc"))

    stack.restack(_places("bca"))

    assert _names(stack.order) == "bxca"


def test_a_new_window_goes_in_front_of_those_away() -> None:
    stack = _stack("ab")

    stack.restack(_places("an"))

    assert _names(stack.order) == "abn"


def test_a_window_with_no_level_stays_behind_the_one_it_is_seen_behind() -> None:
    stack = _stack("ab")
    stack.restack(_places("ab"))

    stack.restack(_places("nab"))

    assert _names(stack.order) == "nab"


def test_a_window_picked_while_away_returns_in_front() -> None:
    stack = _stack("abc")
    stack.restack(_places("bc"))
    stack.lift(_frame("a"))

    assert _names(stack.restack(_places("bca"))) == "bca"


def test_lifting_a_window_with_no_level_keeps_nothing() -> None:
    stack = _stack("ab")

    stack.lift(_frame("n"))

    assert _names(stack.order) == "ab"


def test_a_closed_window_gives_up_its_level() -> None:
    stack = _stack("abc")

    stack.forget(_frame("a"))

    assert _names(stack.order) == "bc"


def test_the_backmost_levels_go_first_beyond_the_limit() -> None:
    stack = FloatStack()
    places = [PlaceKey.of(_frame(f"f{n:03}")) for n in range(130)]

    stack.restack(places)

    assert stack.order == tuple(places[2:])


def test_an_unchanged_order_moves_no_window() -> None:
    frames = [SimpleNamespace(key=_frame(name), frame_id=name) for name in "ab"]
    windows = {name: SimpleNamespace(id_=at) for at, name in enumerate("ab", start=1)}
    context = SimpleNamespace(windows=list(windows.values()))
    # No call that moves a window is there to be made.
    imgui = SimpleNamespace(
        get_current_context=lambda: context,
        internal=SimpleNamespace(find_window_by_name=windows.get),
    )
    placement = WindowPlacement.for_pass(
        free=ContentFits().free_window(
            SimpleNamespace(x=800.0, y=600.0), Rect(0.0, 0.0, 0.0, 0.0)
        ),
        placements={},
        frames=cast("list[Frame]", frames),
    )

    FloatWindows(_stack("ab")).raise_over_tiles(imgui, placement, lambda f: f.frame_id)


def _saved(**extra: object) -> dict[str, object]:
    return {**RoomsContent().to_dict(), **extra}


def test_the_levels_are_read_back_as_saved() -> None:
    content = RoomsContent(stacking=tuple(_places("ba")))

    assert RoomsContent.from_dict(content.to_dict()) == content


def test_a_file_without_levels_loads() -> None:
    older = _saved()
    del older["stacking"]

    assert RoomsContent.from_dict(older).stacking == ()


@pytest.mark.parametrize("bad", ["ab", [1], [["a"]]])
def test_levels_that_are_not_places_are_refused(bad: object) -> None:
    with pytest.raises(ValueError, match=r"."):
        RoomsContent.from_dict(_saved(stacking=bad))
