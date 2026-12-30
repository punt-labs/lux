"""Typed owner of pyghostty's untyped terminal IO and finalizer boundary."""

from __future__ import annotations

from collections.abc import Callable
from typing import Self

from punt_lux.terminal.ffi import Terminal, terminal_title, watch_title
from punt_lux.terminal.ffi_clipboard import ClipboardWrites


class TerminalIO:
    """Bind IO to one native terminal and guard against use after release."""

    _native: Terminal
    _closed: bool
    _title_callback: object  # a cffi callback, opaque to Python
    _clipboard_writes: ClipboardWrites  # holds its callback alive; set on request

    def __new__(cls, native: Terminal) -> Self:
        self = super().__new__(cls)
        self._native = native
        self._closed = False
        return self

    @property
    def native(self) -> Terminal:
        self._check_open()
        return self._native

    @property
    def size(self) -> tuple[int, int]:
        self._check_open()
        return self._native.size

    def on_reply(self, write: Callable[[bytes], None]) -> None:
        self._check_open()
        self._native.on_reply(write)

    @property
    def title(self) -> str:
        """The title last set, as the program wrote it."""
        self._check_open()
        return terminal_title(self._native)

    def on_title(self, changed: Callable[[], None]) -> None:
        """Call ``changed`` whenever a feed sets the title."""
        self._check_open()
        # Held so the callback the library points at stays alive.
        self._title_callback = watch_title(self._native, changed)

    def on_clipboard_write(self, wrote: Callable[[str], None]) -> None:
        """Call ``wrote`` with each text a feed writes to the clipboard."""
        self._check_open()
        self._clipboard_writes = ClipboardWrites(self._native, wrote)

    def feed(self, data: bytes) -> None:
        self._check_open()
        self._native.feed(data)

    def resize(self, cols: int, rows: int) -> None:
        self._check_open()
        self._native.resize(cols, rows, *Terminal.CELL_PIXELS)

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._native.close()

    def _check_open(self) -> None:
        if self._closed:
            raise RuntimeError("native terminal is closed")
