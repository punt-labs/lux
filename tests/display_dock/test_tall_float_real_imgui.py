"""A float too tall for the place it opens at is drawn, with one title bar.

ImGui keeps a window it was not told where to put some way below the menu bar,
and draws its title bar as it begins. So Lux says where a window it holds goes
before it begins: a window moved after that would show its bar in one place and
the rest in another.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.display_log import DisplayLog
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.settings.rooms_file import RoomsFile
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from punt_lux.display.replica import Frame
    from punt_lux.display.tiling.placement import Mode

# Fits the 800 px screen, but not below the place ImGui holds windows to.
_TALL: dict[str, object] = {
    "kind": "draw",
    "id": "board",
    "width": 300,
    "height": 650,
    "commands": [],
}
_BOX: dict[str, object] = {"kind": "checkbox", "id": "cb", "label": "notify me"}
_SIZINGS = [{"auto_resize": True}, {}]


class _Screen:
    """A 1280x800 screen in the theme Lux wears, watching the tall window."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch
        self._start()
        # Each shown pass: did the window stay where its title bar was drawn?
        self.passes: list[bool] = []
        # Each shown pass: how far below the work area was the window drawn?
        self.overhangs: list[float] = []
        keep = FreeWindow.keep

        def watch(window: FreeWindow, frame: Frame, gui: object, mode: Mode) -> None:
            drawn_at, drawn_size = imgui.get_window_pos(), imgui.get_window_size()
            keep(window, frame, gui, mode)
            current = imgui.internal.get_current_window()
            if frame.frame_id == "tall" and not current.hidden:
                at, area = current.pos, window.work_area
                self.passes.append((at.x, at.y) == (drawn_at.x, drawn_at.y))
                bottom = drawn_at.y + drawn_size.y
                self.overhangs.append(max(0.0, bottom - area.y - area.height))

        monkeypatch.setattr(FreeWindow, "keep", watch)

    def _start(self) -> None:
        self.popups = RealImguiPopups(self._monkeypatch)
        imgui.get_io().display_size = imgui.ImVec2(1280.0, 800.0)
        # The app's window library turns this on; ImGui then holds title bars only.
        imgui.get_io().config_windows_move_from_title_bar_only = True
        self.popups.font_scale(14.0 / 13.0)
        self.popups.wear("dark")
        self.popups.on_desktop()

    def keep_layout(self, file: Path) -> None:
        """Restore the layout ``file`` holds, and save to it."""
        self.popups.layout.keep(DisplayLog().record_error, RoomsFile(file))

    def restart(self, file: Path) -> None:
        """Stop the Display, saving its layout, and start another over it."""
        self.popups.layout.save()
        self.popups.destroy()
        self._start()
        self.keep_layout(file)

    def push(self, flags: dict[str, bool], height: int = 650) -> None:
        """Send the window's scene, its drawing ``height`` pixels tall."""
        floating = dict(flags, floating=True)
        drawing = dict(_TALL, height=height)
        self.popups.show_wire("tall", _BOX, drawing, flags=floating)

    def show(self, flags: dict[str, bool], height: int = 650) -> None:
        self.push(flags, height)
        self.popups.frames(12)

    def watched(self, count: int) -> list[bool]:
        """Run ``count`` passes and return those the tall window was shown in."""
        self.passes.clear()
        self.popups.frames(count)
        return list(self.passes)

    def position(self) -> tuple[float, float]:
        at = self.popups.frame_window("tall").pos
        return at.x, at.y


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Screen]:
    screen = _Screen(monkeypatch)
    yield screen
    screen.popups.destroy()


@pytest.mark.parametrize("flags", _SIZINGS)
def test_it_is_drawn_with_one_bar_each_time_it_is_shown(
    screen: _Screen, flags: dict[str, bool]
) -> None:
    for _ in range(3):
        screen.show(flags)

        assert screen.watched(5) == [True] * 5

        screen.popups.remove_scene("tall")
        screen.popups.frames(4)


@pytest.mark.parametrize("flags", _SIZINGS)
@pytest.mark.parametrize("step", [1.0, 3.0])
def test_it_is_drawn_whole_on_every_pass_while_the_screen_shrinks(
    screen: _Screen, flags: dict[str, bool], step: float
) -> None:
    screen.show(flags)
    seen: list[bool] = []
    for k in range(60):
        size = imgui.ImVec2(1280.0, 800.0 - step * (k + 1))
        imgui.get_io().display_size = size
        seen += screen.watched(1)

    assert seen == [True] * 60


def test_a_click_while_the_screen_shrinks_lands(screen: _Screen) -> None:
    screen.show({"auto_resize": True})
    io = imgui.get_io()
    for k in range(30):
        io.display_size = imgui.ImVec2(1280.0, 799.0 - k)
        x, y = screen.position()
        io.add_mouse_pos_event(x + 16.0, y + 52.0)
        if k in (10, 14):
            io.add_mouse_button_event(0, k == 10)
        screen.popups.frames(1)
    screen.popups.frames(4)

    assert [event.element_id for event in screen.popups.queued] == ["cb"]
    assert [event.element_id for event in screen.popups.placements] == ["tall"]


@pytest.mark.parametrize("flags", _SIZINGS)
def test_docking_and_bringing_back_leaves_one_bar(
    screen: _Screen, flags: dict[str, bool]
) -> None:
    screen.show(flags)
    screen.popups.layout._layout._port.dock(screen.popups.key("tall"))
    screen.popups.frames(8)
    screen.popups.layout.undock_last()
    screen.popups.frames(8)

    assert screen.watched(5) == [True] * 5


@pytest.mark.parametrize("flags", _SIZINGS)
def test_another_room_and_back_leaves_one_bar(
    screen: _Screen, flags: dict[str, bool]
) -> None:
    screen.show(flags)
    rooms = screen.popups.layout._layout.rooms
    rooms.switch(2)
    screen.popups.frames(8)
    rooms.switch(1)

    assert all(screen.watched(8))


@pytest.mark.parametrize("flags", _SIZINGS)
def test_floating_a_tile_leaves_one_bar(
    screen: _Screen, flags: dict[str, bool]
) -> None:
    screen.show(flags)
    for _ in range(2):  # tile it, then float it again
        screen.popups.layout.toggle_tiling()
        screen.popups.frames(8)

    assert screen.watched(5) == [True] * 5


def test_a_window_the_user_moved_stays_where_they_put_it(screen: _Screen) -> None:
    screen.show({"auto_resize": True})
    io = imgui.get_io()
    x, y = screen.position()
    io.add_mouse_pos_event(x + 120.0, y + 10.0)
    screen.popups.frames(2)
    io.add_mouse_button_event(0, True)
    screen.popups.frames(2)
    io.add_mouse_pos_event(x + 420.0, y + 10.0)
    screen.popups.frames(3)
    io.add_mouse_button_event(0, False)
    screen.popups.frames(3)
    put = screen.position()
    screen.popups.frames(20)

    assert (put[0], screen.position()) == (x + 300.0, put)


@pytest.mark.parametrize("flags", _SIZINGS)
def test_a_low_window_whose_content_grows_is_drawn_with_one_bar(
    screen: _Screen, flags: dict[str, bool]
) -> None:
    for n in range(10):  # each takes a step down the slots windows open at
        screen.popups.show_text(f"other-{n}")
    screen.popups.frames(4)
    screen.show(flags, height=100)
    low = screen.position()
    screen.push(flags, height=400)
    grown = screen.watched(8)

    # It had to move up to fit, or this shows nothing.
    assert screen.position()[1] < low[1]
    assert grown == [True] * 8


@pytest.mark.parametrize("flags", _SIZINGS)
def test_it_is_never_drawn_over_the_room_bar_while_the_screen_shrinks(
    screen: _Screen, flags: dict[str, bool]
) -> None:
    screen.show(flags)
    screen.overhangs.clear()
    for k in range(60):
        imgui.get_io().display_size = imgui.ImVec2(1280.0, 795.0 - 5.0 * k)
        screen.popups.frames(1)

    assert screen.overhangs == [0.0] * 60


@pytest.mark.parametrize("flags", _SIZINGS)
def test_it_stays_where_it_was_left_after_a_restart(
    screen: _Screen, tmp_path: Path, flags: dict[str, bool]
) -> None:
    file = tmp_path / "rooms.json"
    screen.keep_layout(file)
    screen.show(flags)
    left = screen.position()
    screen.restart(file)
    screen.show(flags)

    assert screen.position() == left


def _press(screen: _Screen, dx: float, dy: float, *, drag: float = 0.0) -> None:
    """Press at an offset from the window's corner, drag down, and let go."""
    io = imgui.get_io()
    x, y = screen.position()
    io.add_mouse_pos_event(x + dx, y + dy)
    screen.popups.frames(2)
    io.add_mouse_button_event(0, True)
    screen.popups.frames(2)
    if drag:
        io.add_mouse_pos_event(x + dx, y + dy + drag)
        screen.popups.frames(3)
    io.add_mouse_button_event(0, False)
    screen.popups.frames(6)


def _rect(screen: _Screen) -> tuple[float, float, float, float]:
    window = screen.popups.frame_window("tall")
    return window.pos.x, window.pos.y, window.size.x, window.size.y


# Opens against the menu bar, and in the first slot of an empty screen.
_HEIGHTS = [672, 100]


@pytest.mark.parametrize("flags", _SIZINGS)
@pytest.mark.parametrize("height", _HEIGHTS)
@pytest.mark.parametrize("grip", ["title", "corner"])
def test_a_press_that_does_not_drag_changes_nothing(
    screen: _Screen, flags: dict[str, bool], height: int, grip: str
) -> None:
    screen.show(flags, height)
    before = _rect(screen)
    _, _, width, tall = before
    at = (120.0, 10.0) if grip == "title" else (width - 3.0, tall - 3.0)
    _press(screen, *at)

    assert _rect(screen) == before


@pytest.mark.parametrize("height", _HEIGHTS)
def test_a_drag_starts_without_a_jump(screen: _Screen, height: int) -> None:
    screen.show({"auto_resize": True}, height)
    x, y = screen.position()
    _press(screen, 120.0, 10.0, drag=1.0)

    assert screen.position() == (x, y + 1.0)


@pytest.mark.parametrize("flags", _SIZINGS)
def test_a_dragged_title_bar_stays_between_the_bars(
    screen: _Screen, flags: dict[str, bool]
) -> None:
    screen.show(flags, 672)
    top = screen.position()[1]
    _press(screen, 120.0, 10.0, drag=-300.0)
    highest = screen.position()[1]
    _press(screen, 120.0, 10.0, drag=900.0)

    assert highest >= top
    assert screen.position()[1] < 800.0 - 56.0
