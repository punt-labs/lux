"""``TerminalView``: the terminal widget for an ImGui window.

It has the same surface as ``imgui_bundle.imgui_terminal.TerminalView``, so
the two are interchangeable: ``feed(bytes)``, the ``on_input`` and
``on_resize`` callbacks, ``render_in_child(id)`` and ``title``. Where the
bytes come from (a local PTY, a daemon, a replay) is the caller's business.

Per frame, ``render()`` fits the grid within the wire's 1024x512-cell limit,
routes focused/hovered input, rebuilds dirty rows and paints the grid.

Single-threaded by design: ``feed`` and ``render`` must be called from the
same thread (the Display's render thread). There is no lock.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Self

from imgui_bundle import ImVec2, imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.option_key import OptionKey
from punt_lux.display.keys.typing_target import TypingTarget
from punt_lux.display.live_context import LiveContext
from punt_lux.display.terminal.buffer import (
    Input,
    MouseFrame,
    RenderState,
    ScreenText,
    TerminalBuffer,
)
from punt_lux.display.terminal.link_gesture import LinkGesture
from punt_lux.display.terminal.painter import CellGrid, Painter
from punt_lux.display.terminal.sizing import ViewSizing
from punt_lux.terminal.colours import TerminalColours
from punt_lux.terminal.ffi import Terminal, lib, string_value

__all__ = ["Overlay", "TerminalView"]

# Paints over a screen just painted, inside its window.
type Overlay = Callable[[RenderState, CellGrid], None]

MIN_COLS, MIN_ROWS = 10, 3
MAX_COLS, MAX_ROWS = 1024, 512
WHEEL_SCROLL_LINES = 3


class TerminalView:
    """A Ghostty terminal drawn and driven inside the current ImGui window."""

    _buffer: TerminalBuffer
    _on_input: Callable[[bytes], None]
    _on_resize: Callable[[int, int], None]
    _sizing: ViewSizing
    _painter: Painter
    _colours: TerminalColours
    _links: LinkGesture
    _render_ms: float
    _closed: bool
    _has_typed: bool

    def __new__(
        cls,
        cols: int = 80,
        rows: int = 24,
        *,
        scrollback: int = 10_000,
        fixed_size: bool = False,
        colours: TerminalColours | None = None,  # PY-TS-14 OK: None is the default
    ) -> Self:
        self = super().__new__(cls)
        self._colours = colours or TerminalColours.dark()
        self._buffer = TerminalBuffer.local(
            (cols, rows), scrollback, self._send, self._colours
        )
        self._on_input = lambda _data: None
        self._on_resize = lambda _cols, _rows: None
        self._sizing = ViewSizing((cols, rows), fixed=fixed_size)
        self._painter = Painter(self._colours)
        self._links = LinkGesture()
        self._render_ms = 0.0  # Python time of the last render(), for diagnostics
        self._closed = self._has_typed = False
        return self

    def close(self) -> None:
        """Release native render and input resources once."""
        if self._closed:
            return
        self._closed = True
        self._buffer.close()

    def adopt(self, term: Terminal, *, is_resent: bool = False) -> None:
        """Install a daemon snapshot; replicas never answer program queries.

        A screen only sent again keeps the keys still waiting to leave.
        """
        replacement = TerminalBuffer(term, self._send, self._colours)
        if is_resent:
            replacement.input.inherit_keyboard(self._buffer.input)
        self._buffer.close()
        self._buffer = replacement
        self._sizing.adopt(replacement.size)

    def resize_from_daemon(self, cols: int, rows: int) -> None:
        self._buffer.resize(cols, rows)
        self._sizing.accept((cols, rows))

    def wear(self, colours: TerminalColours) -> None:
        """Repaint in ``colours`` from the next frame; the program is not told."""
        self._colours = colours
        colours.install(self._buffer.term)
        self._painter = Painter(colours)

    @property
    def has_unsent_keys(self) -> bool:
        """Return whether a key read still waits to be sent."""
        return self._buffer.input.has_unsent_keys

    @property
    def has_typed(self) -> bool:
        """Return whether the last paint made bytes from keys or a paste."""
        return self._has_typed

    # -- data ----------------------------------------------------------------
    def feed(self, data: bytes) -> None:
        """Process output from the program."""
        if data:
            self._buffer.feed(data)

    @property
    def size(self) -> tuple[int, int]:
        return self._sizing.actual[0], self._sizing.actual[1]

    @property
    def cols(self) -> int:
        return self._sizing.actual[0]

    @property
    def rows(self) -> int:
        return self._sizing.actual[1]

    @property
    def title(self) -> str:
        """The window title the program set (OSC 0/2), or ''."""
        return string_value(self._buffer.term, lib.GHOSTTY_TERMINAL_DATA_TITLE)

    def _send(self, data: bytes) -> None:
        self._on_input(data)

    # -- frame ---------------------------------------------------------------
    def paint_snapshot(self) -> None:
        """Draw the latest rows without taking input, focus or resizing the PTY."""
        self.state.update()
        grid = CellGrid.for_current_font(imgui.get_cursor_screen_pos())
        self._painter.paint(self.state, grid, focused=False)

    def render_in_child(
        self,
        str_id: str = "terminal",
        size: ImVec2 | None = None,
        overlay: Overlay = lambda _screen, _grid: None,
    ) -> bool:
        """Render inside a child window (the recommended embedding).

        ``overlay`` paints over the screen and takes no room from it. Return
        whether the keyboard was read for the program.
        """
        # no_nav_inputs: ImGui's built-in Tab focus-cycling runs even without
        # NavEnableKeyboard, and would take Tab (shell completion) away from
        # the program and move focus out of the terminal.
        self._has_typed = False
        flags = (
            imgui.WindowFlags_.no_scrollbar
            | imgui.WindowFlags_.no_scroll_with_mouse
            | imgui.WindowFlags_.no_nav_inputs
        )
        if imgui.begin_child(str_id, size or ImVec2(0, 0), 0, flags):
            has_keys = self.render(overlay)
        else:
            has_keys = False
            self._buffer.input.leave_keyboard()
        imgui.end_child()
        return has_keys

    def render(self, overlay: Overlay = lambda _screen, _grid: None) -> bool:
        """Fit, handle input, update and paint; return whether keys were read."""
        started = time.perf_counter()
        grid = CellGrid.for_current_font(imgui.get_cursor_screen_pos())
        avail = imgui.get_content_region_avail()
        self._fit(int(avail.x / grid.cell_w), int(avail.y / grid.cell_h))
        hovered = imgui.is_window_hovered()
        self._claim_focus(hovered=hovered)
        focused = imgui.is_window_focused()
        self._buffer.screen.end_missed_drag()  # before any key or wheel can scroll
        has_keys = self._read_keyboard(focused=focused, hovered=hovered)
        self._route_mouse(grid, hovered=hovered)
        self._buffer.state.update()
        # The cursor is filled while typing would reach this terminal, whether
        # it has the focus or a click left that on a frame that takes no keys.
        reached = TypingTarget.shared().reaches(focused=focused)
        takes_next = TypingTarget.shared().takes_next_key(
            focused=focused, hovered=hovered
        )
        OptionKey.shared().note_terminal(takes_next_key=takes_next)
        self._painter.paint(self._buffer.state, grid, focused=reached)
        underlined = self._links.underlined(self._buffer.term)
        self._painter.underline_cells(grid, self._buffer.state.rows, underlined)
        overlay(self._buffer.state, grid)
        imgui.dummy(
            ImVec2(
                self._sizing.actual[0] * grid.cell_w,
                self._sizing.actual[1] * grid.cell_h,
            )
        )
        self._render_ms = (time.perf_counter() - started) * 1e3
        return has_keys

    def _fit(self, cols: int, rows: int) -> None:
        cols = min(MAX_COLS, max(MIN_COLS, cols))
        rows = min(MAX_ROWS, max(MIN_ROWS, rows))
        result = self._sizing.fit((cols, rows))
        if result == "local":
            self._buffer.resize(cols, rows)
        if result != "none":
            self._on_resize(cols, rows)

    # -- keyboard ------------------------------------------------------------
    @staticmethod
    def _claim_focus(*, hovered: bool) -> None:
        if hovered and imgui.is_mouse_clicked(imgui.MouseButton_.left):
            imgui.set_window_focus()
        # A frame the layout focused for its terminal's sake gives focus to the
        # window as a whole: the terminal takes it from there, on the next frame.
        if LiveContext().focus_is_on_root_of_current:
            imgui.set_window_focus()

    def _read_keyboard(self, *, focused: bool, hovered: bool) -> bool:
        """Read keys unless unfocused or a click is leaving; return whether read."""
        has_keys = focused and (
            hovered or not imgui.is_mouse_clicked(imgui.MouseButton_.left)
        )
        if has_keys:
            self._handle_keys()
        else:
            self._buffer.input.leave_keyboard()
        return has_keys

    def _handle_keys(self) -> None:
        """Chords the Display claimed stay with it; then ours, then the program's."""
        claimed = KeyClaims.shared().any_claimed
        pastes = self._buffer.input.pastes
        if claimed or self._buffer.screen.take_chord(self.rows):
            self._buffer.input.leave_keyboard()
            self._has_typed = self._buffer.input.pastes != pastes
            return
        if self._buffer.input.poll_keyboard():
            self._has_typed = True
            self._buffer.screen.typed()

    # -- mouse ---------------------------------------------------------------
    def _route_mouse(self, grid: CellGrid, *, hovered: bool) -> None:
        """Offer the mouse to a link, then to the program or the selection."""
        captured = self._buffer.input.mouse_captured
        under_way = self._buffer.screen.dragging or captured
        if self._links.take_mouse(
            self._buffer.links,
            grid,
            self.size,
            is_free=hovered and not under_way,
        ):
            return
        if hovered or under_way:
            self._handle_mouse(grid, hovered=hovered)

    def _handle_mouse(self, grid: CellGrid, *, hovered: bool) -> None:
        # A drag begun here is ours until the button comes up, Shift held or not.
        if not self._buffer.screen.dragging and (
            self._buffer.input.program_wants_mouse(hovered=hovered)
        ):
            self._buffer.input.poll_mouse(
                MouseFrame.at_pointer(grid, self._sizing.actual)
            )
            return
        in_reach = hovered or self._buffer.screen.dragging
        if in_reach and (wheel := imgui.get_io().mouse_wheel):
            self._wheel(wheel)
        cols, rows = self.size
        self._buffer.screen.follow_mouse(grid, (cols, rows), hovered=hovered)

    def _wheel(self, wheel: float) -> None:
        """Scroll back, or send arrows to an alternate-screen program (xterm 1007)."""
        screen = self._buffer.screen
        if screen.on_alternate_screen and self._buffer.term.mode(1007):
            if screen.dragging:  # the mouse is ours: no arrows for the program
                return
            key = lib.GHOSTTY_KEY_ARROW_UP if wheel > 0 else lib.GHOSTTY_KEY_ARROW_DOWN
            for _ in range(WHEEL_SCROLL_LINES):
                self._buffer.input.key(key, 0, None, lib.GHOSTTY_KEY_ACTION_PRESS)
        else:
            screen.scroll_by(-WHEEL_SCROLL_LINES if wheel > 0 else WHEEL_SCROLL_LINES)

    @property
    def term(self) -> Terminal:
        return self._buffer.term

    @property
    def state(self) -> RenderState:
        return self._buffer.state

    @property
    def input(self) -> Input:
        return self._buffer.input

    @property
    def screen(self) -> ScreenText:
        return self._buffer.screen

    @property
    def links(self) -> LinkGesture:
        return self._links

    @property
    def on_input(self) -> Callable[[bytes], None]:
        return self._on_input

    @on_input.setter
    def on_input(self, value: Callable[[bytes], None]) -> None:
        self._on_input = value

    @property
    def on_resize(self) -> Callable[[int, int], None]:
        return self._on_resize

    @on_resize.setter
    def on_resize(self, value: Callable[[int, int], None]) -> None:
        self._on_resize = value

    @property
    def fixed_size(self) -> bool:
        return self._sizing.fixed

    @fixed_size.setter
    def fixed_size(self, value: bool) -> None:
        self._sizing.fixed = value

    @property
    def render_ms(self) -> float:
        return self._render_ms

    @render_ms.setter
    def render_ms(self, value: float) -> None:
        self._render_ms = value
