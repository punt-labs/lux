"""Owned native terminal, encoders, screen text and render cache behind a view."""

from __future__ import annotations

from collections.abc import Callable
from typing import Self

from punt_lux.display.terminal.clipboard import ClipboardActions
from punt_lux.display.terminal.input import Input, MouseFrame
from punt_lux.display.terminal.render_state import RenderState
from punt_lux.display.terminal.screen_link import ScreenLinks
from punt_lux.display.terminal.screen_text import ScreenText
from punt_lux.display.terminal.selection import Selection
from punt_lux.display.terminal.viewport import Viewport
from punt_lux.terminal.colours import TerminalColours
from punt_lux.terminal.ffi import Terminal
from punt_lux.terminal.ffi_terminal import TerminalIO

__all__ = [
    "Input",
    "MouseFrame",
    "RenderState",
    "ScreenText",
    "TerminalBuffer",
]


class TerminalBuffer:
    """A replaceable replica; each buffer owns and releases its native resources."""

    _io: TerminalIO
    _state: RenderState
    _input: Input
    _screen: ScreenText
    _links: ScreenLinks
    _closed: bool

    def __new__(
        cls,
        term: Terminal,
        write: Callable[[bytes], None],
        colours: TerminalColours,
    ) -> Self:
        self = super().__new__(cls)
        colours.install(term)
        self._io = TerminalIO(term)
        self._state = RenderState(term)
        self._input = Input(term, write)
        selection = Selection(term)
        clipboard = ClipboardActions(self._input, selection)
        self._screen = ScreenText(selection, Viewport(term), clipboard)
        self._links = ScreenLinks(term)
        # Per buffer, so a replica replaced on attach still hears the program.
        self._io.on_clipboard_write(clipboard.put)
        self._closed = False
        return self

    @classmethod
    def local(
        cls,
        size: tuple[int, int],
        scrollback: int,
        write: Callable[[bytes], None],
        colours: TerminalColours,
    ) -> Self:
        term = Terminal(*size, scrollback=scrollback)
        buffer = cls(term, write, colours)
        buffer._io.on_reply(write)
        return buffer

    @property
    def term(self) -> Terminal:
        return self._io.native

    @property
    def state(self) -> RenderState:
        return self._state

    @property
    def input(self) -> Input:
        return self._input

    @property
    def screen(self) -> ScreenText:
        return self._screen

    @property
    def links(self) -> ScreenLinks:
        return self._links

    @property
    def size(self) -> tuple[int, int]:
        return self._io.size

    def feed(self, data: bytes) -> None:
        self._io.feed(data)
        self._links.forget()

    def resize(self, cols: int, rows: int) -> None:
        self._io.resize(cols, rows)
        self._links.forget()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._input.close()
            self._state.close()
            self._io.close()
