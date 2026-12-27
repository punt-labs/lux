"""The text a program writes to the clipboard through one native terminal."""

from __future__ import annotations

import logging
from collections.abc import Callable
from types import TracebackType
from typing import ClassVar, Protocol, Self, cast, final

from punt_lux.terminal.ffi import Terminal, ffi, handle, lib

logger = logging.getLogger(__name__)


class _Borrowed(Protocol):
    """A ``GhosttyString`` the library owns until the callback returns."""

    ptr: object
    len: int


class _Content(Protocol):
    mime: _Borrowed
    data: _Borrowed


class _Write(Protocol):
    """The part of ``GhosttyClipboardWrite`` read here."""

    contents: list[_Content]
    contents_len: int


class _Buffer(Protocol):
    def __getitem__(self, index: slice) -> bytes: ...


class _Ffi(Protocol):
    """The parts of cffi that pyghostty's stubs leave out."""

    def callback(
        self,
        signature: str,
        called: Callable[[object, object, _Write], None],
        *,
        onerror: Callable[[type[BaseException], BaseException, TracebackType], None],
    ) -> object: ...

    def buffer(self, pointer: object, size: int) -> _Buffer: ...

    def new(self, signature: str, value: int) -> object: ...


class _Library(Protocol):
    """The clipboard options, which pyghostty's stubs leave out."""

    GHOSTTY_TERMINAL_OPT_CLIPBOARD_WRITE: int
    GHOSTTY_TERMINAL_OPT_CLIPBOARD_WRITE_MAX_BYTES: int

    def ghostty_terminal_set(
        self, terminal: object, option: int, value: object
    ) -> int: ...


@final
class ClipboardWrites:
    """Hand each textual clipboard write of one terminal to ``wrote``.

    Only writes are registered: with no read callback the library gives a program
    that asks for the clipboard nothing. Every location (clipboard, primary,
    selection) counts as the one clipboard.
    """

    # The library's own limit does not apply to OSC 52, so it is checked here;
    # setting it too bounds what the chunked (kitty) protocol may accumulate.
    MAX_BYTES: ClassVar[int] = 1024 * 1024

    _wrote: Callable[[str], None]
    _callback: object  # a cffi callback, opaque to Python

    def __new__(cls, term: Terminal, wrote: Callable[[str], None]) -> Self:
        self = super().__new__(cls)
        self._wrote = wrote
        binding, library = cast("_Ffi", ffi), cast("_Library", lib)
        # onerror: an exception cannot cross into C, and cffi's default report
        # would print a traceback that may quote the text.
        self._callback = binding.callback(
            "GhosttyTerminalClipboardWriteFn", self._hear, onerror=self._failed
        )
        limit = binding.new("size_t*", cls.MAX_BYTES)
        for option, value in (
            (library.GHOSTTY_TERMINAL_OPT_CLIPBOARD_WRITE_MAX_BYTES, limit),
            (library.GHOSTTY_TERMINAL_OPT_CLIPBOARD_WRITE, self._callback),
        ):
            if library.ghostty_terminal_set(handle(term), option, value):
                msg = f"libghostty-vt refused clipboard option {option}"
                raise RuntimeError(msg)
        return self

    def _hear(self, _terminal: object, _userdata: object, write: _Write) -> None:
        for index in range(write.contents_len):
            content = write.contents[index]
            if self._bytes(content.mime) == b"text/plain":
                self._offer(content.data)
                return

    def _offer(self, data: _Borrowed) -> None:
        """Pass on text of a sensible size; ignore anything else."""
        if not 0 < data.len <= self.MAX_BYTES:
            logger.debug("clipboard write of %d bytes ignored", data.len)
            return
        raw = self._bytes(data)
        # NUL would silently cut the text short in the system clipboard.
        if b"\0" in raw:
            logger.debug("clipboard write holding NUL ignored")
            return
        try:
            text = raw.decode()
        except UnicodeDecodeError:  # its message would quote the content
            logger.debug("clipboard write that is not UTF-8 ignored")
            return
        self._wrote(text)

    @staticmethod
    def _bytes(borrowed: _Borrowed) -> bytes:
        return cast("_Ffi", ffi).buffer(borrowed.ptr, borrowed.len)[:]

    @staticmethod
    def _failed(
        kind: type[BaseException], _error: BaseException, _trace: TracebackType
    ) -> None:
        logger.error("clipboard write not applied: %s", kind.__name__)
