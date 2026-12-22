"""WindowPlacement -- where each frame's window goes in one render pass."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame

_HUB = HubId.stub()


class _Calls:
    """A scripted ImGui that records the placement calls and flag values."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, object, object]] = []
        self.Cond_ = SimpleNamespace(
            always=SimpleNamespace(value=1), first_use_ever=SimpleNamespace(value=4)
        )
        self.WindowFlags_ = SimpleNamespace(
            no_move=SimpleNamespace(value=4),
            no_resize=SimpleNamespace(value=2),
            no_title_bar=SimpleNamespace(value=1),
        )

    def set_next_window_pos(self, pos: object, cond: object) -> None:
        self.calls.append(("pos", pos, cond))

    def set_next_window_size(self, size: object, cond: object) -> None:
        self.calls.append(("size", size, cond))


def _placement(
    placements: dict[HubScopedKey, Placement] | None = None,
) -> WindowPlacement:
    return WindowPlacement.for_pass(
        SimpleNamespace(x=2000.0, y=1000.0),
        placements=placements or {},
        frames=(),
        fits=ContentFits(),
    )


def _frame(*elements: object) -> Frame:
    scene = SimpleNamespace(elements=list(elements))
    stand_in = SimpleNamespace(
        hub=_HUB,
        frame_id="f1",
        cascade_index=0,
        scenes={"s": scene},
        initial_size=(300, 200),
    )
    return cast("Frame", stand_in)


def _key() -> HubScopedKey:
    return HubScopedKey(_HUB, "f1")


def test_window_placement_is_frozen() -> None:
    placement = _placement()
    with pytest.raises(AttributeError):
        placement.max_size = (1.0, 2.0)  # type: ignore[misc]


def test_a_pass_opens_frames_at_three_quarters_of_the_region_at_most() -> None:
    assert _placement().max_size == (1500.0, 750.0)


def test_a_pass_never_caps_a_frame_below_the_floor() -> None:
    placement = WindowPlacement.for_pass(
        SimpleNamespace(x=100.0, y=100.0),
        placements={},
        frames=(),
        fits=ContentFits(),
    )
    assert placement.max_size == (400.0, 300.0)


def test_a_markdown_frame_may_open_as_tall_as_the_work_area_allows() -> None:
    page = MarkdownElement(id="doc", content="# A page")
    assert _placement().max_height(_frame(page)) == 1000.0 - 40.0 - 16.0


def test_any_other_frame_still_stops_at_the_cap() -> None:
    assert _placement().max_height(_frame()) == 750.0


def test_a_tile_is_pinned_to_its_rect_every_frame() -> None:
    placement = _placement({_key(): Placement(Mode.TILED, Rect(10, 20, 300, 200))})
    imgui = _Calls()
    placement.place(_frame(), cast("Any", imgui), "f1")
    assert imgui.calls == [
        ("pos", (10, 20), 1),
        ("size", (300, 200), 1),
    ]


def test_a_floating_frame_takes_its_seed_rect_on_first_use_only() -> None:
    placement = _placement({_key(): Placement(Mode.FLOATING, Rect(200, 120, 600, 360))})
    imgui = _Calls()
    placement.place(_frame(), cast("Any", imgui), "f1")
    assert imgui.calls == [
        ("pos", (200, 120), 4),
        ("size", (600, 360), 4),
    ]


def test_a_fitted_frame_is_pinned_to_its_cell() -> None:
    placement = _placement({_key(): Placement(Mode.FITTED, Rect(4, 4, 100, 80))})
    imgui = _Calls()
    placement.place(_frame(), cast("Any", imgui), "f1")
    assert imgui.calls[0] == ("pos", (4, 4), 1)


def test_a_tile_is_neither_moved_nor_resized_and_has_no_title_bar() -> None:
    placement = _placement({_key(): Placement(Mode.TILED, Rect(0, 0, 1, 1))})
    assert placement.window_flags(_frame(), cast("Any", _Calls())) == 4 | 2 | 1


def test_a_free_or_floating_frame_adds_no_flags() -> None:
    imgui = cast("Any", _Calls())
    assert _placement().window_flags(_frame(), imgui) == 0
    floating = _placement({_key(): Placement(Mode.FLOATING, Rect(0, 0, 1, 1))})
    assert floating.window_flags(_frame(), imgui) == 0


def test_a_frame_the_layout_does_not_name_is_free() -> None:
    assert _placement().of(_frame()).mode is Mode.FREE


def test_a_tile_keeps_imguis_item_width() -> None:
    placement = _placement({_key(): Placement(Mode.TILED, Rect(0, 0, 300, 200))})
    pushes: list[float] = []
    imgui = SimpleNamespace(push_item_width=pushes.append, get_font_size=lambda: 10.0)
    with placement.item_width(_frame(), cast("Any", imgui)):
        pass
    assert pushes == []


class _Chip(_Calls):
    """A scripted ImGui that fails if the chip draws anything."""

    def get_style(self) -> object:
        raise AssertionError("a floating frame has no chip")


def _offering(frame: Frame) -> Frame:
    cast("Any", frame).end_button = SimpleNamespace(offered=True)
    return frame


def test_a_floating_frame_has_no_chip_and_keeps_its_title_bar() -> None:
    floating = _placement({_key(): Placement(Mode.FLOATING, Rect(0, 0, 1, 1))})
    frame = _offering(_frame())
    assert floating.has_title_bar(frame)
    assert floating.paint_chip(frame, cast("Any", _Chip()), "t") == "none"


def test_a_tile_has_no_title_bar() -> None:
    tiled = _placement({_key(): Placement(Mode.TILED, Rect(0, 0, 1, 1))})
    assert not tiled.has_title_bar(_frame())
