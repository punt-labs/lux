"""Ctrl (Cmd on macOS) underlines the link under the pointer; a click opens it.

With ImGui's macOS behaviours Cmd arrives as ``key_ctrl``, so one test serves
both systems.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.browser_opener import BrowserOpener
from punt_lux.display.terminal.painter import CellGrid
from punt_lux.display.terminal.screen_link import CellSpan, ScreenLink, ScreenLinks
from punt_lux.display.terminal.viewport import Viewport
from punt_lux.terminal.ffi import Terminal

__all__ = ["LinkGesture"]


@dataclass(frozen=True, slots=True)
class _Pointed:
    """A link and the viewport cell the pointer was on when it was found there."""

    link: ScreenLink
    cell: tuple[int, int]
    covered: tuple[CellSpan, ...]  # the viewport cells that showed it then

    def covers(self, cell: tuple[int, int]) -> bool:
        col, row = cell
        return any(row == y and x0 <= col <= x1 for y, x0, x1 in self.covered)


@final
class LinkGesture:
    """One terminal's link under the pointer, and the click that opens it."""

    # A Display has one desktop, so its terminals share one browser. Until it is
    # installed a click opens nothing.
    _browser: ClassVar[BrowserOpener] = BrowserOpener.detached()

    _shown: _Pointed | None  # None: nothing is underlined
    _press: _Pointed | None  # None: no link holds the button
    _seen: int  # the last frame a held press was drawn
    __slots__ = ("_press", "_seen", "_shown")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._shown = self._press = None
        self._seen = 0
        return self

    @classmethod
    def install(cls, browser: BrowserOpener) -> None:
        """Open every terminal's clicked links with ``browser``."""
        cls._browser = browser

    def take_mouse(
        self,
        links: ScreenLinks,
        grid: CellGrid,
        size: tuple[int, int],
        *,
        is_free: bool,
    ) -> bool:
        """Return whether the left button is a link's this frame.

        ``is_free`` says the pointer is on this terminal with no drag under way.
        The program and the selection see nothing of a button that is a link's.
        """
        if self._press is not None and self._follow_press(links, grid, size):
            return True
        self._shown = self._offered(links, grid, size) if is_free else None
        if self._shown is None or not imgui.is_mouse_clicked(imgui.MouseButton_.left):
            return False
        self._press, self._seen = self._shown, imgui.get_frame_count()
        self._follow_press(links, grid, size)  # it may come up in this same frame
        return True

    def underlined(self, term: Terminal) -> tuple[CellSpan, ...]:
        """Return the cells to underline, by row of the viewport."""
        if self._shown is None:
            return ()
        return self._shown.link.in_view(Viewport(term).top)

    @staticmethod
    def _offered(
        links: ScreenLinks, grid: CellGrid, size: tuple[int, int]
    ) -> _Pointed | None:  # None: the modifier is up, or no link is pointed at
        if not imgui.get_io().key_ctrl:
            return None
        if (cell := LinkGesture._cell(grid, size)) is None:
            return None
        link = links.at(cell)
        if link is None:
            return None
        return _Pointed(link, cell, link.in_view(links.top))

    def _follow_press(
        self, links: ScreenLinks, grid: CellGrid, size: tuple[int, int]
    ) -> bool:
        """Follow a held press; return whether this frame's button is still its."""
        press, frame = self._press, imgui.get_frame_count()
        is_unseen, self._seen = frame - self._seen > 1, frame
        left = imgui.MouseButton_.left
        if press is not None and not is_unseen and imgui.is_mouse_released(left):
            self._press = None
            self._open_if_on_link(press, links, self._cell(grid, size))
            return True
        if is_unseen or not imgui.is_mouse_down(left):
            self._press = None  # it came up where this terminal could not see
            return False
        return True

    def _open_if_on_link(
        self,
        press: _Pointed,
        links: ScreenLinks,
        cell: tuple[int, int] | None,  # None: off the screen
    ) -> None:
        """Open the pressed link unless the pointer has left it.

        Output may scroll it away while the button is down, which is no leaving:
        a release where the link was, or where it now is, still opens it.
        """
        if cell is None:
            return
        if cell != press.cell and not press.covers(cell):
            link = links.at(cell)
            if link is None or link.url != press.link.url:
                return
        # The address can carry a token, so it goes nowhere but the browser.
        self._browser.open(press.link.url, "terminal link")

    @staticmethod
    def _cell(
        grid: CellGrid, size: tuple[int, int]
    ) -> tuple[int, int] | None:  # None: the pointer is off the cells
        mouse = imgui.get_mouse_pos()
        low, high = grid.origin, grid.on_pixel(*size)
        if not (low.x <= mouse.x < high.x and low.y <= mouse.y < high.y):
            return None
        return grid.cell_at(mouse.x, mouse.y, *size)
