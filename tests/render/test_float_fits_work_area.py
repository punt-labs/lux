"""A frame Lux places itself opens between the menu bar and the Room bar.

Real ImGui frames, so the rect read back is the one ImGui settled on.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.replica.frame import Frame
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

_SIZES = [(1200.0, 800.0), (2400.0, 1400.0)]
_MENU = 19.0
_BAR = 30.0
_SLOTS = range(24)
_NOWHERE = Rect(0.0, 0.0, 0.0, 0.0)


@pytest.fixture(params=_SIZES, ids=["small", "large"])
def display(request: pytest.FixtureRequest) -> Iterator[tuple[float, float]]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(*request.param)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield request.param
    imgui.destroy_context()


def _frame(slot: int, initial_size: tuple[int, int] | None = None) -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id=f"f{slot}",
        title="F",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        cascade_index=slot,
        initial_size=initial_size,
        generation=FrameGeneration.never_shown(),
    )


def _area(display: tuple[float, float]) -> Rect:
    return Rect(0.0, _MENU, display[0], display[1] - _MENU - _BAR)


def _opened(
    frame: Frame,
    display: tuple[float, float],
    content: tuple[float, float],
    placements: dict[HubScopedKey, Placement] | None = None,
) -> Rect:
    """Open ``frame`` as the render loop does and return the rect it settles at."""
    fits = ContentFits()
    rect = Rect(0.0, 0.0, 0.0, 0.0)
    for _ in range(6):
        imgui.new_frame()
        placement = WindowPlacement.for_pass(
            free=fits.free_window(
                imgui.ImVec2(display[0], display[1] - _MENU), _area(display)
            ),
            placements=placements or {},
            frames=(),
        )
        placement.place(frame, imgui, frame.frame_id)
        imgui.begin(frame.frame_id)
        placement.keep_fitted(frame, imgui)
        imgui.dummy(imgui.ImVec2(*content))
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        rect = Rect(pos.x, pos.y, size.x, size.y)
        imgui.end()
        imgui.end_frame()
    return rect


def _is_inside(rect: Rect, area: Rect) -> bool:
    return (
        rect.x >= area.x
        and rect.y >= area.y
        and rect.x + rect.width <= area.x + area.width
        and rect.y + rect.height <= area.y + area.height
    )


@pytest.mark.parametrize(
    ("initial_size", "content"),
    [
        (None, (300.0, 3000.0)),
        (None, (300.0, 450.0)),
        ((900, 700), (100.0, 100.0)),
        ((3000, 3000), (100.0, 100.0)),
    ],
    ids=["tall-content", "panel", "sized", "oversized"],
)
def test_every_cascade_slot_opens_inside_the_work_area(
    display: tuple[float, float],
    initial_size: tuple[int, int] | None,
    content: tuple[float, float],
) -> None:
    area = _area(display)
    outside = {
        slot: rect
        for slot in _SLOTS
        if not _is_inside(
            rect := _opened(_frame(slot, initial_size), display, content), area
        )
    }
    assert outside == {}


def test_a_low_slot_lifts_a_panel_rather_than_squashing_it(
    display: tuple[float, float],
) -> None:
    high = _opened(_frame(0), display, (300.0, 450.0))
    low = _opened(_frame(20), display, (300.0, 450.0))
    assert low.height == high.height


def test_a_frame_that_fits_its_slot_stays_there(
    display: tuple[float, float],
) -> None:
    rect = _opened(_frame(2), display, (300.0, 100.0))
    assert (rect.x, rect.y) == (90.0, _MENU + 90.0)


# The menu bar is as tall as its text: 14 gives 40, 11.5 less.
@pytest.mark.parametrize("menu", [33.0, 40.0], ids=["size-11.5", "size-14"])
def test_the_first_frame_opens_as_far_below_the_bar_as_from_the_left(
    display: tuple[float, float], monkeypatch: pytest.MonkeyPatch, menu: float
) -> None:
    monkeypatch.setitem(globals(), "_MENU", menu)

    rect = _opened(_frame(0), display, (300.0, 100.0))

    assert (rect.x, rect.y - menu) == (30.0, 30.0)


def test_a_returning_frame_keeps_its_rect(display: tuple[float, float]) -> None:
    frame = _frame(0)
    chosen = Rect(100.0, display[1] - 200.0, 400.0, 300.0)
    returning = {
        HubScopedKey(frame.hub, frame.frame_id): Placement(Mode.RETURNING, chosen)
    }
    assert _opened(frame, display, (100.0, 100.0), returning) == chosen


def test_a_place_the_user_dragged_to_is_left_alone(
    display: tuple[float, float],
) -> None:
    frame = _frame(0)
    opened = _opened(frame, display, (300.0, 100.0))
    io, low = imgui.get_io(), display[1] - 40.0
    io.add_mouse_pos_event(opened.x + 60.0, opened.y + 8.0)
    _opened(frame, display, (300.0, 100.0))
    io.add_mouse_button_event(0, True)
    _opened(frame, display, (300.0, 100.0))
    io.add_mouse_pos_event(160.0, low + 8.0)
    _opened(frame, display, (300.0, 100.0))
    io.add_mouse_button_event(0, False)

    assert _opened(frame, display, (300.0, 100.0)).y == low


def _passes(
    frame: Frame,
    content: tuple[float, float],
    fits: ContentFits,
    count: int = 8,
    mode: Mode = Mode.FREE,
    rect: Rect = _NOWHERE,
    before_content: Callable[[], None] = lambda: None,
) -> Rect:
    """Run ``count`` passes over ``frame`` at the display's size now."""
    placements = {HubScopedKey(frame.hub, frame.frame_id): Placement(mode, rect)}
    seen = _NOWHERE
    for _ in range(count):
        display = imgui.get_io().display_size
        imgui.new_frame()
        placement = WindowPlacement.for_pass(
            free=fits.free_window(
                imgui.ImVec2(display.x, display.y - _MENU),
                _area((display.x, display.y)),
            ),
            placements=placements,
            frames=(),
        )
        placement.place(frame, imgui, frame.frame_id)
        imgui.begin(frame.frame_id)
        placement.keep_fitted(frame, imgui)
        before_content()
        imgui.dummy(imgui.ImVec2(*content))
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        seen = Rect(pos.x, pos.y, size.x, size.y)
        imgui.end()
        imgui.end_frame()
    return seen


def _resize_display(display: tuple[float, float]) -> Rect:
    imgui.get_io().display_size = imgui.ImVec2(*display)
    return _area(display)


def _drag(
    frame: Frame,
    fits: ContentFits,
    grab: tuple[float, float],
    by: tuple[float, float],
    content: tuple[float, float] = (300.0, 100.0),
) -> None:
    """Press the mouse at ``grab``, move it ``by``, and let go."""
    io = imgui.get_io()
    io.add_mouse_pos_event(*grab)
    _passes(frame, content, fits, 2)
    io.add_mouse_button_event(0, True)
    _passes(frame, content, fits, 2)
    for step in range(1, 5):
        io.add_mouse_pos_event(
            grab[0] + by[0] * step / 4.0, grab[1] + by[1] * step / 4.0
        )
        _passes(frame, content, fits, 1)
    io.add_mouse_button_event(0, False)
    _passes(frame, content, fits, 2)


def test_a_frame_that_grows_after_opening_stays_inside(
    display: tuple[float, float],
) -> None:
    frame, fits = _frame(18), ContentFits()
    _passes(frame, (300.0, 20.0), fits)

    grown = _passes(frame, (300.0, 3000.0), fits)

    assert _is_inside(grown, _area(display))


def test_a_frame_moved_back_inside_gives_its_content_no_extra_room(
    display: tuple[float, float],
) -> None:
    frame, fits = _frame(18), ContentFits()
    opened = _passes(frame, (300.0, 20.0), fits)
    margins: set[float] = set()

    def note_margin() -> None:
        bottom = imgui.get_window_pos().y + imgui.get_window_size().y
        start, room = imgui.get_cursor_screen_pos(), imgui.get_content_region_avail()
        margins.add(bottom - start.y - room.y)

    grown = _passes(frame, (300.0, 900.0), fits, before_content=note_margin)

    assert grown.y < opened.y  # it was moved up
    assert _is_inside(grown, _area(display))
    assert margins == {imgui.get_style().window_padding.y}


@pytest.mark.parametrize("initial_size", [None, (500, 600)], ids=["panel", "sized"])
def test_a_shrinking_work_area_keeps_an_open_frame_inside(
    display: tuple[float, float], initial_size: tuple[int, int] | None
) -> None:
    frame, fits = _frame(6, initial_size), ContentFits()
    _passes(frame, (300.0, 450.0), fits)

    area = _resize_display((700.0, 450.0))

    assert _is_inside(_passes(frame, (300.0, 450.0), fits), area)


@pytest.mark.usefixtures("display")
def test_a_frame_the_user_moved_is_not_moved_when_it_grows() -> None:
    frame, fits = _frame(0), ContentFits()
    opened = _passes(frame, (300.0, 100.0), fits)
    _drag(frame, fits, (opened.x + 60.0, opened.y + 8.0), (100.0, 300.0))
    moved = _passes(frame, (300.0, 100.0), fits)
    assert (moved.x, moved.y) != (opened.x, opened.y)

    grown = _passes(frame, (300.0, 3000.0), fits)

    assert (grown.x, grown.y) == (moved.x, moved.y)


@pytest.mark.usefixtures("display")
def test_a_frame_the_user_resized_is_not_moved_when_the_area_shrinks() -> None:
    frame, fits = _frame(6), ContentFits()
    opened = _passes(frame, (300.0, 100.0), fits)
    grip = (opened.x + opened.width - 3.0, opened.y + opened.height - 3.0)
    _drag(frame, fits, grip, (80.0, 120.0))
    sized = _passes(frame, (300.0, 100.0), fits)
    assert sized.height > opened.height

    _resize_display((700.0, 400.0))

    assert _passes(frame, (300.0, 100.0), fits) == sized


def test_a_restored_frame_is_not_moved_when_it_grows(
    display: tuple[float, float],
) -> None:
    frame, fits = _frame(0), ContentFits()
    saved = Rect(100.0, display[1] - 200.0, 400.0, 150.0)
    _passes(frame, (300.0, 100.0), fits, 1, Mode.RETURNING, saved)

    grown = _passes(frame, (300.0, 3000.0), fits)

    assert (grown.x, grown.y) == (saved.x, saved.y)


def test_a_frame_back_from_a_tile_where_lux_had_it_is_still_kept_inside(
    display: tuple[float, float],
) -> None:
    frame, fits = _frame(18), ContentFits()
    opened = _passes(frame, (300.0, 20.0), fits)
    _passes(frame, (300.0, 20.0), fits, 2, Mode.TILED, Rect(0.0, _MENU, 600.0, 300.0))
    _passes(frame, (300.0, 20.0), fits, 1, Mode.RETURNING, opened)

    grown = _passes(frame, (300.0, 3000.0), fits)

    assert _is_inside(grown, _area(display))


def test_a_click_on_the_title_bar_does_not_release_the_hold(
    display: tuple[float, float],
) -> None:
    frame, fits = _frame(18), ContentFits()
    opened = _passes(frame, (300.0, 20.0), fits)
    title = (opened.x + 60.0, opened.y + 8.0)
    _drag(frame, fits, title, (0.0, 0.0), (300.0, 20.0))

    grown = _passes(frame, (300.0, 3000.0), fits)

    assert _is_inside(grown, _area(display))


@pytest.mark.usefixtures("display")
def test_a_press_on_the_resize_grip_does_not_release_the_hold() -> None:
    frame, fits = _frame(6), ContentFits()
    opened = _passes(frame, (300.0, 100.0), fits)
    grip = (opened.x + opened.width - 3.0, opened.y + opened.height - 3.0)
    _drag(frame, fits, grip, (0.0, 0.0))

    area = _resize_display((700.0, 300.0))

    assert _is_inside(_passes(frame, (300.0, 3000.0), fits), area)


def test_a_drag_of_a_few_pixels_releases_the_hold(
    display: tuple[float, float],
) -> None:
    frame, fits = _frame(18), ContentFits()
    opened = _passes(frame, (300.0, 20.0), fits)
    title = (opened.x + 60.0, opened.y + 8.0)
    _drag(frame, fits, title, (4.0, -4.0), (300.0, 20.0))

    grown = _passes(frame, (300.0, 3000.0), fits)

    assert (grown.x, grown.y) == (opened.x + 4.0, opened.y - 4.0)


@pytest.mark.usefixtures("display")
def test_a_resize_of_a_few_pixels_releases_the_hold() -> None:
    frame, fits = _frame(6), ContentFits()
    opened = _passes(frame, (300.0, 100.0), fits)
    grip = (opened.x + opened.width - 3.0, opened.y + opened.height - 3.0)
    _drag(frame, fits, grip, (5.0, 5.0))
    sized = _passes(frame, (300.0, 100.0), fits)
    assert (sized.width, sized.height) != (opened.width, opened.height)

    _resize_display((700.0, 300.0))

    assert _passes(frame, (300.0, 100.0), fits) == sized
