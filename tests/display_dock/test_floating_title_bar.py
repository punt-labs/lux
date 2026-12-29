"""A floating frame's title bar: the dash docks it, and no collapse arrow shows."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.look_dot import LookDot
from punt_lux.display.theme.scale import Scale
from punt_lux.display.title_bar_slots import TitleBarSlots

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.display_dock.dock_display import DockDisplay

# The centres of the title bar's right-hand slots, in title-bar heights from the
# window's right edge: the close button's slot, then the one left of it.
_RIGHTMOST = 17 / 24
_SECOND = 35 / 24


def _press_title(display: DockDisplay, frame: str, *, from_right: float) -> None:
    window = display.base.frame_window(frame)
    band = FloatBorder.title_band()
    display.base.click_in(frame, dx=window.size.x - from_right * band, dy=band / 2)


def _show(display: DockDisplay, **flags: bool) -> None:
    display.base.show_wire(
        "panel",
        {"kind": "text", "id": "t", "content": "a small control panel"},
        flags={"floating": True, **flags},
    )
    display.base.frames(4)


@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_the_dash_docks_a_floating_frame(
    dock_display: DockDisplay, scale: float
) -> None:
    _show(dock_display)
    style = imgui.get_style()
    band = FloatBorder.title_band()
    style.font_scale_dpi = scale  # the desktop's scale
    Scale.follow(style)
    dock_display.base.frames(30)  # the frame refits to the larger text
    assert FloatBorder.title_band() == pytest.approx(band * scale, abs=1)

    try:
        _press_title(dock_display, "panel", from_right=_SECOND)

        assert dock_display.docked() == {"panel"}
    finally:
        style.font_scale_dpi = 1.0
        Scale.follow(style)


def test_without_a_close_button_the_dash_takes_its_place(
    dock_display: DockDisplay,
) -> None:
    dock_display.base.show_wire(
        "panel",
        {"kind": "text", "id": "t", "content": "a small control panel"},
        flags={"floating": True},
        end_action="none",
    )
    dock_display.base.frames(4)

    _press_title(dock_display, "panel", from_right=_RIGHTMOST)

    assert dock_display.docked() == {"panel"}


def _drag_corner(display: DockDisplay, frame: str, *, width: float) -> None:
    """Drag ``frame``'s bottom-right grip until it is ``width`` wide."""
    window = display.base.frame_window(frame)
    io = imgui.get_io()
    corner = window.pos.x + window.size.x - 3, window.pos.y + window.size.y - 3
    io.add_mouse_pos_event(*corner)
    display.base.frames(2)
    io.add_mouse_button_event(0, True)
    display.base.frames(1)
    io.add_mouse_pos_event(window.pos.x + width - 3, corner[1])
    display.base.frames(3)
    io.add_mouse_button_event(0, False)
    display.base.frames(3)


def test_a_long_title_is_cut_short_of_the_buttons_at_every_width(
    dock_display: DockDisplay, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ImGui keeps the name a window was created with, so read what begin is
    # given, measured in the face begin draws it in.
    painted: list[tuple[str, float]] = []
    begin = imgui.begin

    def recording(
        name: str, p_open: bool | None = None, flags: int = 0
    ) -> tuple[bool, bool | None]:
        title, _, identity = name.partition("###")
        if "panel" in identity:
            painted.append((title, imgui.calc_text_size(title).x))
        return begin(name, p_open, flags)

    monkeypatch.setattr(imgui, "begin", recording)
    dock_display.base.show_wire(
        "panel",
        {"kind": "text", "id": "t", "content": "x"},
        size=(600, 200),
        flags={"floating": True},
        title="Open pull requests awaiting review, oldest first " * 4,
    )
    dock_display.base.frames(4)
    widths: list[float] = []
    titles: list[str] = []
    for target in (None, 320.0, 560.0):
        if target is not None:
            _drag_corner(dock_display, "panel", width=target)
        width = dock_display.base.frame_window("panel").size.x
        title, text = painted[-1]
        buttons = TitleBarSlots().reserved_width(FloatBorder.title_band())

        assert title.endswith("\u2026")
        assert FloatBorder.title_pad() + text <= width - buttons
        assert {shown for shown, _ in painted[-3:]} == {title}  # no flicker
        widths.append(width)
        titles.append(title)

    assert widths[1] < widths[0]
    assert len(titles[1]) < len(titles[0])
    assert len(titles[2]) > len(titles[1])


def test_a_floating_frame_has_no_collapse_arrow(dock_display: DockDisplay) -> None:
    _show(dock_display)

    window = dock_display.base.frame_window("panel")

    assert window.flags & imgui.WindowFlags_.no_collapse.value


def test_a_no_collapse_frame_offers_no_dash(dock_display: DockDisplay) -> None:
    _show(dock_display, no_collapse=True)

    _press_title(dock_display, "panel", from_right=_SECOND)

    assert dock_display.docked() == set()


def test_a_frame_without_a_title_bar_has_no_stray_dash(
    dock_display: DockDisplay,
) -> None:
    _show(dock_display, no_title_bar=True)

    _press_title(dock_display, "panel", from_right=_SECOND)

    assert dock_display.docked() == set()


def _double_click(
    display: DockDisplay,
    x: float,
    y: float,
    *,
    after_first: Callable[[], None] | None = None,
) -> None:
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    display.base.frames(2)
    for down in (True, False):
        io.add_mouse_button_event(0, down)
        display.base.frames(1)
    if after_first is not None:
        after_first()
    display.base.frames(3)
    for down in (True, False):
        io.add_mouse_button_event(0, down)
        display.base.frames(1)
    display.base.frames(3)


def _double_click_in(display: DockDisplay, *, dx: float, dy: float) -> None:
    window = display.base.frame_window("panel")
    _double_click(display, window.pos.x + dx, window.pos.y + dy)


def test_a_double_click_on_the_title_docks_the_frame(
    dock_display: DockDisplay,
) -> None:
    _show(dock_display)

    _double_click_in(dock_display, dx=20, dy=FloatBorder.title_band() / 2)

    assert dock_display.docked() == {"panel"}


def test_a_double_click_on_the_info_button_does_not_dock(
    dock_display: DockDisplay,
) -> None:
    _show(dock_display)
    band = FloatBorder.title_band()
    width = dock_display.base.frame_window("panel").size.x
    disc = width - TitleBarSlots().info_inset(band) - TitleBarSlots().size(band) / 2

    _double_click_in(dock_display, dx=disc, dy=band / 2)

    assert dock_display.docked() == set()


def test_a_double_click_on_close_does_not_dock(dock_display: DockDisplay) -> None:
    _show(dock_display)
    band = FloatBorder.title_band()
    width = dock_display.base.frame_window("panel").size.x

    _double_click_in(dock_display, dx=width - _RIGHTMOST * band, dy=band / 2)

    assert dock_display.docked() == set()


def test_a_double_click_in_the_content_does_not_dock(
    dock_display: DockDisplay,
) -> None:
    _show(dock_display)

    _double_click_in(dock_display, dx=20, dy=FloatBorder.title_band() + 14)

    assert dock_display.docked() == set()


@pytest.mark.parametrize("flag", ["no_collapse", "no_title_bar"])
def test_a_double_click_does_not_dock_a_frame_that_offers_no_dock(
    dock_display: DockDisplay, flag: str
) -> None:
    _show(dock_display, **{flag: True})

    _double_click_in(dock_display, dx=20, dy=FloatBorder.title_band() / 2)

    assert dock_display.docked() == set()


def test_a_double_click_on_a_covered_title_does_not_dock(
    dock_display: DockDisplay,
) -> None:
    _show(dock_display)
    dock_display.base.show_wire(
        "cover",
        {"kind": "text", "id": "c", "content": "on top"},
        size=(400, 300),
        flags={"floating": True},
    )
    dock_display.base.frames(4)
    under = dock_display.base.frame_window("panel")
    band = FloatBorder.title_band()
    x, y = under.pos.x + 20, under.pos.y + band / 2
    over = dock_display.base.frame_window("cover")
    io = imgui.get_io()
    # Drag the cover by its title until its content lies over the panel's title.
    io.add_mouse_pos_event(over.pos.x + 30, over.pos.y + band / 2)
    dock_display.base.frames(2)
    io.add_mouse_button_event(0, True)
    dock_display.base.frames(1)
    io.add_mouse_pos_event(under.pos.x + 30, under.pos.y - 100 + band / 2)
    dock_display.base.frames(3)
    io.add_mouse_button_event(0, False)
    dock_display.base.frames(30)
    cover = dock_display.base.frame_window("cover")
    assert cover.pos.x < x < cover.pos.x + cover.size.x
    assert cover.pos.y + band < y < cover.pos.y + cover.size.y

    _double_click(dock_display, x, y)

    assert dock_display.docked() == set()


def test_a_drag_by_the_title_moves_the_frame(dock_display: DockDisplay) -> None:
    _show(dock_display)
    window = dock_display.base.frame_window("panel")
    start = window.pos.x, window.pos.y
    y = start[1] + FloatBorder.title_band() / 2
    io = imgui.get_io()
    io.add_mouse_pos_event(start[0] + 20, y)
    dock_display.base.frames(2)
    io.add_mouse_button_event(0, True)
    dock_display.base.frames(1)
    io.add_mouse_pos_event(start[0] + 140, y + 90)
    dock_display.base.frames(3)
    io.add_mouse_button_event(0, False)
    dock_display.base.frames(3)

    moved = dock_display.base.frame_window("panel").pos
    assert moved.x > start[0] + 60
    assert dock_display.docked() == set()


def _drag(
    display: DockDisplay, start: tuple[float, float], end: tuple[float, float]
) -> None:
    io = imgui.get_io()
    io.add_mouse_pos_event(*start)
    display.base.frames(2)
    io.add_mouse_button_event(0, True)
    display.base.frames(1)
    io.add_mouse_pos_event(*end)
    display.base.frames(3)
    io.add_mouse_button_event(0, False)
    display.base.frames(30)


@pytest.mark.parametrize(
    ("from_right", "docked"), [(_SECOND, {"top"}), (_RIGHTMOST, set())]
)
def test_the_second_press_of_a_button_double_click_leaves_the_frame_below(
    dock_display: DockDisplay, from_right: float, docked: set[str]
) -> None:
    # Wider below, so the upper buttons lie over the lower title.
    for name, width in (("under", 500), ("top", 300)):
        dock_display.base.show_wire(
            name,
            {"kind": "text", "id": f"{name}-t", "content": "a small control panel"},
            size=(width, 120),
            flags={"floating": True},
        )
        dock_display.base.frames(4)
    under = dock_display.base.frame_window("under")
    top = dock_display.base.frame_window("top")
    half = FloatBorder.title_band() / 2
    _drag(
        dock_display,
        (top.pos.x + 30, top.pos.y + half),
        (under.pos.x + 30, under.pos.y + half),
    )
    top = dock_display.base.frame_window("top")
    assert (top.pos.x, top.pos.y) == (under.pos.x, under.pos.y)

    def hub_removes_a_closed_frame() -> None:
        if from_right == _RIGHTMOST:
            dock_display.base.dispose_frame("top")

    _double_click(
        dock_display,
        top.pos.x + top.size.x - from_right * 2 * half,
        top.pos.y + half,
        after_first=hub_removes_a_closed_frame,
    )

    assert dock_display.docked() == docked


def test_an_auto_resize_frame_is_wide_enough_for_its_title_and_dash(
    dock_display: DockDisplay,
) -> None:
    dock_display.base.show_wire(
        "panel",
        {"kind": "text", "id": "t", "content": "ok"},
        flags={"floating": True, "auto_resize": True},
        title="Build status",
    )
    dock_display.base.frames(6)

    window = dock_display.base.frame_window("panel")
    band = FloatBorder.title_band()
    needed = (
        FloatBorder.title_pad()
        + imgui.calc_text_size("Build status").x
        + TitleBarSlots().reserved_width(band)
    )
    assert window.size.x >= needed


def _painted_title(
    display: DockDisplay,
    monkeypatch: pytest.MonkeyPatch,
    title: str,
    *,
    width: int,
) -> str:
    """Return the title begin is given for a float ``width`` wide."""
    painted: list[str] = []
    begin = imgui.begin

    def recording(
        name: str, p_open: bool | None = None, flags: int = 0
    ) -> tuple[bool, bool | None]:
        shown, _, identity = name.partition("###")
        if "panel" in identity:
            painted.append(shown)
        return begin(name, p_open, flags)

    monkeypatch.setattr(imgui, "begin", recording)
    display.base.show_wire(
        "panel",
        {"kind": "text", "id": "t", "content": "x"},
        size=(width, 200),
        flags={"floating": True},
        title=title,
    )
    display.base.frames(4)
    return painted[-1]


def test_a_narrow_float_loses_the_front_of_its_name_and_keeps_the_last_part(
    dock_display: DockDisplay, monkeypatch: pytest.MonkeyPatch
) -> None:
    title = "build-server-7.example.com :: floating-minimize :: deploy log"

    shown = _painted_title(dock_display, monkeypatch, title, width=320)

    assert shown.startswith("\u2026")
    assert shown.endswith(" :: deploy log")


def test_a_last_part_too_long_for_a_float_keeps_its_number(
    dock_display: DockDisplay, monkeypatch: pytest.MonkeyPatch
) -> None:
    title = "host :: owner :: vim ~/Coding/punt-labs/lux/docs/user-guide.md (2)"

    shown = _painted_title(dock_display, monkeypatch, title, width=260)

    assert shown.startswith("vim")
    assert shown.endswith("\u2026 (2)")


def test_a_name_that_fits_a_float_is_untouched(
    dock_display: DockDisplay, monkeypatch: pytest.MonkeyPatch
) -> None:
    title = "host :: owner :: vim (2)"

    assert _painted_title(dock_display, monkeypatch, title, width=600) == title


def _auto_resize_width(display: DockDisplay, **flags: bool) -> float:
    """Return the width of a floating ``auto_resize`` frame holding one word."""
    display.base.show_wire(
        "panel",
        {"kind": "text", "id": "t", "content": "ok"},
        flags={"floating": True, "auto_resize": True, **flags},
        title="Deploy",
    )
    display.base.frames(6)
    return float(display.base.frame_window("panel").size.x)


def test_an_untitled_auto_resize_frame_keeps_the_width_of_its_content(
    dock_display: DockDisplay,
) -> None:
    width = _auto_resize_width(dock_display, no_title_bar=True)

    assert width < 3 * FloatBorder.title_band()


def test_a_titled_auto_resize_frame_fits_its_title_buttons_and_dot(
    dock_display: DockDisplay,
) -> None:
    width = _auto_resize_width(dock_display)

    with FontLoader.header_face():
        text = imgui.calc_text_size("Deploy").x
        blank = imgui.calc_text_size(" ").x
    buttons = TitleBarSlots().reserved_width(FloatBorder.title_band())
    dot_and_gap = 2 * LookDot.radius() + Scale.px(6.0)
    dot_room = math.ceil(dot_and_gap / blank) * blank  # kept as whole blanks
    needed = FloatBorder.title_pad() + dot_room + text + buttons
    margin = 2 * imgui.get_style().item_inner_spacing.x + 1
    assert needed <= width <= needed + margin
