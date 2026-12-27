"""Frames the user docked together stay docked when Lux gives one another size."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Literal, Self, final

import pytest
from imgui_bundle import imgui

from tests.display.test_font_refit_real_imgui import (
    _ONE_INCH,
    _TABLE,
    _Desk,
    _picture,
    desk,
    pixels_per_inch,
    start,
    textures,
)

if TYPE_CHECKING:
    from pathlib import Path

    from tests.display.images.painted_picture import FakeTextures

__all__ = ["desk", "pixels_per_inch", "start", "textures"]

type _Dock = Literal["tabbed", "beside"]
type _Refit = Literal["font", "swap"]

_BOTH_DOCKS: Final = pytest.mark.parametrize("dock", ["tabbed", "beside"])
_BOTH_REFITS: Final = pytest.mark.parametrize("refit", ["font", "swap"])
_FRAMES: Final = ("host", "guest")


@final
class _DockedPair:
    """A table and a picture frame, the picture dropped onto the table by hand."""

    _desk: _Desk
    _folder: Path

    def __new__(
        cls, desk: _Desk, folder: Path, dock: _Dock, at: tuple[float, float]
    ) -> Self:
        self = super().__new__(cls)
        self._desk = desk
        self._folder = folder
        # A drag repeated from one spot is otherwise a double-click.
        imgui.get_io().mouse_double_click_time = 0.0
        desk.show("host", _TABLE)
        desk.drag_title("host", at)
        desk.show("guest", _picture(folder, 300, 200))
        self._drop(dock)
        return self

    def _drop(self, dock: _Dock) -> None:
        """Let go of the guest over the host's middle, or the mark right of it."""
        x, y = self._desk.place("host")
        width, height = self._desk.size("host")
        aside = 3.6 * imgui.get_font_size() if dock == "beside" else 0.0
        middle = (x + width / 2 + aside, y + height / 2)
        self._desk.drag_title("guest", (middle[0] - 60.0, middle[1] - 8.0))
        self._desk.paint()

    def refit(self, refit: _Refit) -> None:
        if refit == "font":
            self._desk.take(17.0)
        else:
            self._desk.show("guest", _TABLE)

    def rects(self) -> list[tuple[int, tuple[float, float], tuple[int, int]]]:
        """Return each frame's dock (0 for none), place and size."""
        return [
            (
                self._desk.display.frame_window(frame).dock_id,
                self._desk.place(frame),
                self._desk.size(frame),
            )
            for frame in _FRAMES
        ]

    def pull_out(self, to: tuple[float, float]) -> tuple[float, float]:
        """Drag the guest out by its tab, leaving its corner near ``to``."""
        window = self._desk.display.frame_window("guest")
        bar = window.dock_node.tab_bar
        tab = next(tab for tab in bar.tabs if tab.window.id_ == window.id_)
        grip = (bar.bar_rect.min.x + tab.offset + 20.0, bar.bar_rect.min.y + 8.0)
        io = imgui.get_io()
        io.add_mouse_pos_event(*grip)
        self._desk.paint(2)
        io.add_mouse_button_event(0, True)
        self._desk.paint(2)
        for step in (0.5, 1.0):
            io.add_mouse_pos_event(
                round(grip[0] + (to[0] + 60.0 - grip[0]) * step),
                round(grip[1] + (to[1] + 8.0 - grip[1]) * step),
            )
            self._desk.paint(3)
        io.config_docking_with_shift = True  # let go without docking again
        self._desk.paint(2)
        io.add_mouse_button_event(0, False)
        self._desk.paint(1)
        return self._desk.place("guest")


@_ONE_INCH
@_BOTH_DOCKS
@_BOTH_REFITS
def test_docked_frames_keep_their_dock_and_place_through_a_refit(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, dock: _Dock, refit: _Refit
) -> None:
    pair = _DockedPair(desk, tmp_path, dock, (300.0, 300.0))
    before = pair.rects()
    assert all(dock_id for dock_id, _, _ in before)
    assert (before[0][1] == before[1][1]) == (dock == "tabbed")

    pair.refit(refit)

    assert pair.rects() == before


@_ONE_INCH
@_BOTH_DOCKS
@_BOTH_REFITS
def test_a_frame_pulled_out_after_a_docked_refit_stays_where_it_is_put(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, dock: _Dock, refit: _Refit
) -> None:
    pair = _DockedPair(desk, tmp_path, dock, (300.0, 300.0))
    pair.refit(refit)

    put = pair.pull_out((60.0, 80.0))
    size = desk.size("guest")
    desk.paint()

    assert not desk.display.frame_window("guest").dock_id
    assert abs(put[0] - 60.0) < 100
    assert abs(put[1] - 80.0) < 40
    assert (desk.place("guest"), desk.size("guest")) == (put, size)


@_ONE_INCH
@_BOTH_DOCKS
@_BOTH_REFITS
def test_a_frame_pulled_out_of_a_hung_dock_is_held_inside_by_the_next_refit(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, dock: _Dock, refit: _Refit
) -> None:
    """The dock hung over the bottom edge; the frame pulled out of it does not."""
    pair = _DockedPair(desk, tmp_path, dock, (300.0, 580.0))
    host = desk.display.frame_window("host")
    assert host.dock_id
    assert host.pos.y + host.size.y > 800
    pair.refit(refit)
    height = desk.size("guest")[1]
    area = desk.display.layout._dock.area_above(imgui.get_main_viewport())
    put = pair.pull_out((200.0, area.y + area.height - height - 2.0))
    assert put == desk.nearest_inside("guest", put)

    desk.take(24.0)

    assert desk.size("guest")[1] > height
    assert desk.place("guest") == desk.nearest_inside("guest", put)
