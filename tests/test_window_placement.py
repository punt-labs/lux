"""WindowPlacement -- where each frame's window goes in one render pass."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.float_stack import FloatStack
from punt_lux.display.float_windows import FloatWindows
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.replica import Frame
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.title_bar_floor import TitleBarFloor
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.wire.model import Element

_HUB = HubId.stub()


_NO_COLLAPSE = 32


class _Calls:
    """A scripted ImGui that records the placement calls and flag values."""

    def __init__(
        self, display_order: tuple[str, ...] = ("back", "front", "tile")
    ) -> None:
        self.calls: list[tuple[str, object, object]] = []
        self.Cond_ = SimpleNamespace(
            always=SimpleNamespace(value=1), first_use_ever=SimpleNamespace(value=4)
        )
        self.WindowFlags_ = SimpleNamespace(
            no_move=SimpleNamespace(value=4),
            no_resize=SimpleNamespace(value=2),
            no_title_bar=SimpleNamespace(value=1),
            no_collapse=SimpleNamespace(value=_NO_COLLAPSE),
            no_bring_to_front_on_focus=SimpleNamespace(value=8192),
        )
        self.raised: list[str] = []
        self.windows = {
            name: SimpleNamespace(name=f"created as {name}", id_=window_id, key=name)
            for name, window_id in (("tile", 9), ("back", 2), ("front", 5))
        }
        self.internal = SimpleNamespace(
            find_window_by_name=self.windows.get,
            bring_window_to_display_front=self._raise,
        )
        self._display_order = display_order

    def get_current_context(self) -> SimpleNamespace:
        """Return a context whose windows run back to front."""
        return SimpleNamespace(windows=[self.windows[n] for n in self._display_order])

    def _raise(self, window: SimpleNamespace) -> None:
        self.raised.append(str(window.key))

    def set_next_window_pos(self, pos: object, cond: object) -> None:
        self.calls.append(("pos", pos, cond))

    def set_next_window_size(self, size: object, cond: object) -> None:
        self.calls.append(("size", size, cond))


_NO_AREA = Rect(0.0, 0.0, 0.0, 0.0)


def _free(width: float = 2000.0, height: float = 1000.0) -> FreeWindow:
    region = SimpleNamespace(x=width, y=height)
    return FreeWindow.within(region, _NO_AREA, ContentFits())


def _placement(
    placements: dict[HubScopedKey, Placement] | None = None,
) -> WindowPlacement:
    return WindowPlacement.for_pass(
        free=_free(),
        placements=placements or {},
        frames=(),
    )


def _frame(*elements: Element) -> Frame:
    scene = SceneMessage(id="s", elements=list(elements), frame_id="f1")
    return Frame(
        hub=_HUB,
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes={"s": scene},
        scene_order=["s"],
        initial_size=(300, 200),
        generation=FrameGeneration.never_shown(),
    )


def _key() -> HubScopedKey:
    return HubScopedKey(_HUB, "f1")


def test_window_placement_is_frozen() -> None:
    placement = _placement()
    with pytest.raises(AttributeError):
        placement.free = _free()  # type: ignore[misc]


def test_a_pass_opens_frames_at_three_quarters_of_the_region_at_most() -> None:
    assert _placement().free.max_size == (1500.0, 750.0)


def test_a_pass_never_caps_a_frame_below_the_floor() -> None:
    placement = WindowPlacement.for_pass(
        free=_free(100.0, 100.0),
        placements={},
        frames=(),
    )
    assert placement.free.max_size == (400.0, 300.0)


def test_a_floating_page_is_not_cut_down_to_a_later_slots_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Frames take cascade slots as they arrive, so after a restart a page can
    # hold a later slot than the one it was sized in.
    page = MarkdownElement(id="doc", content="# A page")
    frame = cast(
        "Frame",
        SimpleNamespace(
            hub=_HUB,
            frame_id="f1",
            key=_key(),
            cascade_index=20,
            scenes={"s": SimpleNamespace(elements=[page])},
            hints=SimpleNamespace(initial_size=None, flags={}),
        ),
    )
    imgui: Any = _Calls()
    imgui.windows["f1"] = SimpleNamespace(size_full=SimpleNamespace(y=900.0))
    caps: list[tuple[float, float]] = []
    imgui.get_frame_height = lambda: 20.0

    def narrow(*_: object) -> float:
        return 100.0

    def constrain(_low: object, high: tuple[float, float]) -> None:
        caps.append(high)

    monkeypatch.setattr(TitleBarFloor, "minimum_width", narrow)
    imgui.set_next_window_size_constraints = constrain

    _placement().place(frame, imgui, "f1")

    assert caps[0][1] == 900.0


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


def test_a_tile_is_neither_moved_nor_resized_and_has_no_title_bar() -> None:
    placement = _placement({_key(): Placement(Mode.TILED, Rect(0, 0, 1, 1))})
    assert placement.window_flags(_frame(), cast("Any", _Calls())) == 4 | 2 | 1


def _raised_after(
    tile_mode: Mode,
    float_placement: Placement,
    display_order: tuple[str, ...] = ("back", "front", "tile"),
    windowless: tuple[str, ...] = (),
) -> list[str]:
    """Return the windows lifted to the front, in order, for tile/back/front."""
    placements = {
        HubScopedKey(_HUB, "tile"): Placement(tile_mode, Rect(0, 0, 1, 1)),
        HubScopedKey(_HUB, "back"): float_placement,
        HubScopedKey(_HUB, "front"): float_placement,
    }
    frames = [
        cast(
            "Frame",
            SimpleNamespace(hub=_HUB, frame_id=name, key=HubScopedKey(_HUB, name)),
        )
        for name in ("tile", "front", "back")
    ]
    imgui = _Calls(display_order)
    for name in windowless:
        del imgui.windows[name]
    placement = WindowPlacement.for_pass(
        free=_free(),
        placements=placements,
        frames=frames,
    )
    FloatWindows(FloatStack()).raise_over_tiles(
        cast("Any", imgui), placement, lambda f: f.frame_id
    )
    return imgui.raised


@pytest.mark.parametrize("tile_mode", [Mode.TILED, Mode.FULLSCREEN])
def test_floats_are_lifted_above_a_tile_that_was_just_focused(
    tile_mode: Mode,
) -> None:
    floating = Placement(Mode.FLOATING, Rect(0, 0, 1, 1))
    assert _raised_after(tile_mode, floating) == ["back", "front"]


def test_floats_already_above_every_tile_are_left_alone() -> None:
    floating = Placement(Mode.FLOATING, Rect(0, 0, 1, 1))
    order = ("tile", "back", "front")
    assert _raised_after(Mode.TILED, floating, order) == []


def test_lifted_floats_keep_the_order_they_already_have() -> None:
    floating = Placement(Mode.FLOATING, Rect(0, 0, 1, 1))
    order = ("front", "back", "tile")
    assert _raised_after(Mode.TILED, floating, order) == ["front", "back"]


@pytest.mark.parametrize(
    ("windowless", "lifted"),
    [("back", ["front"]), ("front", ["back"]), ("tile", [])],
)
def test_a_frame_without_a_window_is_left_out_of_the_lift(
    windowless: str, lifted: list[str]
) -> None:
    floating = Placement(Mode.FLOATING, Rect(0, 0, 1, 1))
    order = tuple(name for name in ("back", "front", "tile") if name != windowless)

    assert _raised_after(Mode.TILED, floating, order, (windowless,)) == lifted


def _float_flags(*, focus: str | None, selected: str | None) -> int:
    key = None if focus is None else HubScopedKey(_HUB, focus)
    chosen = None if selected is None else HubScopedKey(_HUB, selected)
    placement = WindowPlacement.for_pass(
        free=_free(),
        placements={},
        frames=(),
        focus_target=key,
        selected=chosen,
    )
    return placement.window_flags(_frame(), cast("Any", _Calls()))


def test_a_float_holding_focus_only_for_keys_is_not_raised_by_it() -> None:
    assert _float_flags(focus="f1", selected="other") == 8192 | _NO_COLLAPSE


def test_a_float_that_is_selected_takes_focus_and_comes_to_the_front() -> None:
    assert _float_flags(focus="f1", selected="f1") == _NO_COLLAPSE


def test_floats_by_default_are_lifted_above_tiles_too() -> None:
    assert _raised_after(Mode.TILED, Placement.free()) == ["back", "front"]


def test_a_free_or_floating_frame_only_loses_the_collapse_arrow() -> None:
    imgui = cast("Any", _Calls())
    assert _placement().window_flags(_frame(), imgui) == _NO_COLLAPSE
    floating = _placement({_key(): Placement(Mode.FLOATING, Rect(0, 0, 1, 1))})
    assert floating.window_flags(_frame(), imgui) == _NO_COLLAPSE


def test_a_frame_the_layout_does_not_name_is_free() -> None:
    assert _placement().of(_frame()).mode is Mode.FREE


def test_a_tile_keeps_imguis_item_width() -> None:
    placement = _placement({_key(): Placement(Mode.TILED, Rect(0, 0, 300, 200))})
    pushes: list[float] = []
    imgui = SimpleNamespace(push_item_width=pushes.append, get_font_size=lambda: 10.0)
    with placement.item_width(_frame(), cast("Any", imgui)):
        pass
    assert pushes == []


def test_a_floating_frame_keeps_its_title_bar() -> None:
    floating = _placement({_key(): Placement(Mode.FLOATING, Rect(0, 0, 1, 1))})
    assert floating.has_title_bar(_frame())


def test_a_tile_has_no_title_bar() -> None:
    tiled = _placement({_key(): Placement(Mode.TILED, Rect(0, 0, 1, 1))})
    assert not tiled.has_title_bar(_frame())
