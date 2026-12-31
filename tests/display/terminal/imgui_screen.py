"""A terminal in a real ImGui window, for tests that drive mouse and keys."""

from __future__ import annotations

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from typing import Self, final
from unittest.mock import Mock

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.painter import CellGrid, Painter
from punt_lux.display.terminal.view import TerminalView

__all__ = ["Screen", "numbered", "screen", "shown"]


@final
class Screen:
    """One terminal in a real ImGui window, with a recording system clipboard."""

    view: TerminalView
    clipboard: list[str]
    shown: bool  # a hidden terminal is not drawn at all
    held: bool  # input piles up, to arrive with the next frame that runs
    _paint: Mock

    def __new__(cls, view: TerminalView, paint: Mock) -> Self:
        self = super().__new__(cls)
        self.view, self._paint = view, paint
        self.clipboard, self.shown, self.held = [], True, False
        return self

    def frame(self, frames: int = 2) -> None:
        for _ in range(0 if self.held else frames):
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            imgui.set_next_window_pos(ImVec2(0, 0))
            imgui.set_next_window_size(ImVec2(700, 600))
            imgui.begin("terminal window")
            if self.shown:  # 308 leaves a strip under the last row
                self.view.render_in_child("terminal", ImVec2(0, 308))
            imgui.end()
            imgui.render()

    @property
    def grid(self) -> CellGrid:
        """Where the cells were last painted."""
        grid: CellGrid = self._paint.call_args.args[1]
        return grid

    def point(self, col: int, row: int = 0, *, dx: float = 0.5) -> None:
        """Move the pointer to ``dx`` of the way across a cell."""
        grid = self.grid
        imgui.get_io().add_mouse_pos_event(
            grid.origin.x + (col + dx) * grid.cell_w,
            grid.origin.y + (row + 0.5) * grid.cell_h,
        )
        self.frame()

    def point_below(self, col: int, by: float) -> None:
        """Move the pointer ``by`` pixels under the last row."""
        grid = self.grid
        imgui.get_io().add_mouse_pos_event(
            grid.origin.x + (col + 0.5) * grid.cell_w,
            grid.origin.y + self.view.rows * grid.cell_h + by,
        )
        self.frame()

    def key(self, key: imgui.Key, *, down: bool) -> None:
        imgui.get_io().add_key_event(key, down)
        self.frame()

    def wheel(self, notches: float) -> None:
        imgui.get_io().add_mouse_wheel_event(0, notches)
        self.frame()

    def hold_input(self) -> None:
        """Deliver what follows, up to ``deliver``, in one frame."""
        imgui.get_io().config_input_trickle_event_queue = False
        self.held = True

    def deliver(self) -> None:
        self.held = False
        self.frame()

    def button(self, *, down: bool) -> None:
        imgui.get_io().add_mouse_button_event(0, down)
        self.frame()

    def drag(self, *cols: int) -> None:
        self.point(cols[0])
        self.button(down=True)
        for col in cols[1:]:
            self.point(col)
        self.button(down=False)

    def clicks(self, count: int, col: int) -> None:
        self.point(col)
        for _ in range(count):
            self.button(down=True)
            self.button(down=False)


@contextmanager
def shown(
    monkeypatch: pytest.MonkeyPatch, view: TerminalView | None = None
) -> Generator[Screen]:
    """Show ``view``, or a new terminal, in a real ImGui window."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    # ImGui swaps Ctrl and Cmd on a Mac; a test of that turns it on itself.
    io.config_mac_osx_behaviors = False
    io.display_size = ImVec2(800, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    paint = Mock()
    monkeypatch.setattr(Painter, "paint", paint)
    view = view or TerminalView()
    screen = Screen(view, paint)
    monkeypatch.setattr(imgui, "set_clipboard_text", screen.clipboard.append)
    screen.frame()
    view.feed(b"alpha bravo charlie")
    screen.frame()
    try:
        yield screen
    finally:
        view.close()
        imgui.destroy_context()


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> Iterator[Screen]:
    with shown(monkeypatch) as opened:
        yield opened


def numbered(first: int, last: int) -> bytes:
    """Lines of output that say where they are."""
    return b"".join(b"\r\nline %d" % n for n in range(first, last))
