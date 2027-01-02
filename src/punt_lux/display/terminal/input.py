"""ImGui keyboard, mouse and paste → bytes for the program (ADR-0004).

The widget never builds escape sequences itself. Ghostty's encoders decide
the bytes from the terminal's current modes: cursor-key and keypad modes, the
kitty keyboard protocol, mouse tracking mode and format (X10/SGR/…) and
bracketed paste. This module only translates ImGui events into Ghostty event
objects. The only exception is wheel-to-arrows, an xterm convention for
programs that use the alternate screen without the mouse (``less``, ``man``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from imgui_bundle import imgui

from punt_lux.display.terminal.input_events import (
    KeyboardEvents,
    KeyEncoding,
    MouseEvents,
)
from punt_lux.terminal.ffi import Terminal, ffi, lib

if TYPE_CHECKING:
    from pyghostty._ffi import Pointer

    from punt_lux.display.terminal.painter import CellGrid

__all__ = ["Input", "MouseFrame"]


@dataclass(frozen=True, slots=True)
class MouseFrame:
    """The pointer, relative to the grid origin, and the grid's geometry."""

    x: float
    y: float
    grid: CellGrid
    cols: int
    rows: int
    hovered: bool = True

    def program_position(self, *, pixels: bool) -> tuple[int, int]:
        """Map the painted grid to the virtual pixels reported to the program."""
        width, height = Terminal.CELL_PIXELS
        x, y = self.grid.origin.x + self.x, self.grid.origin.y + self.y
        col, row = self.grid.cell_at(x, y, self.cols, self.rows)
        if not pixels:
            return col * width, row * height
        # Ghostty adds one for cell reports but emits SGR pixels as-is.
        low = self.grid.on_pixel(col, row)
        high = self.grid.on_pixel(col + 1, row + 1)
        return (
            col * width + self._pixel(x, low.x, high.x, width),
            row * height + self._pixel(y, low.y, high.y, height),
        )

    def _pixel(self, value: float, start: float, end: float, extent: int) -> int:
        # Small fonts can paint fewer device pixels than the program sees.
        if value >= end - 1 / self.grid.pixel_scale and value > start:
            return extent
        index = int((value - start) * extent / (end - start))
        return min(extent, max(1, index + 1))

    @classmethod
    def at_pointer(
        cls,
        grid: CellGrid,
        size: tuple[int, int],
    ) -> Self:
        mouse = imgui.get_mouse_pos()
        cols, rows = size
        # An out-of-bounds drag ends at the last painted device pixel, not
        # one logical unit before the nominal (unsnapped) grid boundary.
        edge = grid.on_pixel(cols, rows)
        pixel = 1 / grid.pixel_scale
        return cls(
            max(0, min(mouse.x, edge.x - pixel) - grid.origin.x),
            max(0, min(mouse.y, edge.y - pixel) - grid.origin.y),
            grid,
            cols,
            rows,
            imgui.is_window_hovered(),
        )


class Input:
    """Owns one terminal's key and mouse encoders; sends bytes via ``write``."""

    _term: Terminal
    _write: Callable[[bytes], None]
    _keys: KeyEncoding
    _keyboard: KeyboardEvents
    _mouse: MouseEvents
    _pastes: int
    _out: Pointer[bytes]
    _out_len: Pointer[int]

    def __new__(cls, term: Terminal, write: Callable[[bytes], None]) -> Self:
        self = super().__new__(cls)
        self._term = term
        self._write = write
        self._keys = KeyEncoding()
        self._keyboard = KeyboardEvents()
        self._mouse = MouseEvents()
        self._pastes = 0
        self._out = ffi.new("char[]", 256)
        self._out_len = ffi.new("size_t*")
        return self

    def close(self) -> None:
        self._keys.close()
        self._mouse.close()

    @property
    def mouse_captured(self) -> bool:
        return self._mouse.captured

    # -- keyboard ----------------------------------------------------------
    @property
    def has_unsent_keys(self) -> bool:
        """Return whether a key read still waits to be sent."""
        return self._keyboard.has_unsent

    def inherit_keyboard(self, previous: Input) -> None:
        """Carry on with ``previous``'s keys, those not yet sent included."""
        self._keyboard = previous._keyboard

    def poll_keyboard(self) -> bool:
        """Send presses, repeats, releases and committed text from this frame."""
        return self._keyboard.poll(self.key)

    def leave_keyboard(self) -> None:
        """Send the keys already typed, on a frame that reads none."""
        self._keyboard.leave(self.key)

    def key(self, key: int, mods: int, text: str | None, action: int) -> bool:
        """Encode and send one key event. True if it produced bytes."""
        return self._emit(
            self._keys.encode(
                self._term, (key, mods, text, action), self._out, self._out_len
            )
        )

    # -- paste -------------------------------------------------------------
    @property
    def pastes(self) -> int:
        """Return how many pastes have been sent."""
        return self._pastes

    def paste(self, text: str) -> None:
        """Send pasted text: bracketed when the program asked (mode 2004).

        Ghostty also neutralises control characters (an embedded
        ``ESC[201~`` cannot end the paste early) and maps newlines to CR
        when not bracketed.
        """
        if not text:
            return
        self.leave_keyboard()  # keys typed before the paste reach it first
        data = text.encode()
        src = ffi.new("char[]", data)  # rewritten in place by the encoder
        out = ffi.new("char[]", len(data) + 16)  # room for the two brackets
        n = ffi.new("size_t*")
        bracketed = self._term.mode(2004)
        if lib.ghostty_paste_encode(src, len(data), bracketed, out, len(out), n) == 0:
            self._pastes += 1
            self._write(ffi.buffer(out, n[0])[:])

    # -- mouse -------------------------------------------------------------
    def program_wants_mouse(self, *, hovered: bool = True) -> bool:
        """Retain captured buttons; new gestures require tracking and hover."""
        tracking = bool(self._term.get("mouse_tracking", "bool"))
        return self._mouse.captured or (
            hovered and tracking and not imgui.get_io().key_shift
        )

    def poll_mouse(self, frame: MouseFrame) -> None:
        """Forward this frame's buttons, motion and wheel to the program."""
        self._mouse.poll(frame, self._term, self._out, self._out_len, self._emit)

    def _emit(self, result: int) -> bool:
        """Send the encoder's output, if any. True if bytes were sent."""
        if result != 0 or not self._out_len[0]:
            return False
        self._write(ffi.buffer(self._out, self._out_len[0])[:])
        return True
