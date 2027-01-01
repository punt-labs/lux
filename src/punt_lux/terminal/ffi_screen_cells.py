"""The characters, links and soft wraps of a terminal's screen, read cell by cell.

Rows count from the top of scrollback. Every read goes straight to the native
screen, so it holds only until the terminal next changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal, Protocol, Self, cast, final

from punt_lux.terminal.ffi import Terminal, ffi, init_sized, lib

__all__ = ["ScreenCell", "ScreenCells"]

_CODEPOINTS: Final = 32
_URI_BYTES: Final = 8192
_UNHELD: Final = "\ufffd"  # stands for what is too large to hold

# ``tail`` is the second cell of a wide character; ``head`` is the cell left
# blank before a wide character that wrapped to the next row.
type CellWidth = Literal["narrow", "wide", "tail", "head"]


class _Out(Protocol):
    """A cdata the library writes its answer into."""

    def __getitem__(self, index: int) -> int: ...


class _Bytes(Protocol):
    def __getitem__(self, index: slice) -> bytes: ...


class _Ffi(Protocol):
    """The parts of cffi that pyghostty's stubs leave out."""

    def new(self, signature: str, length: int = ...) -> _Out: ...

    def buffer(self, pointer: object, size: int) -> _Bytes: ...


class _Library(Protocol):
    """The grid-reference reads, which pyghostty's stubs leave out."""

    GHOSTTY_CELL_DATA_WIDE: int
    GHOSTTY_CELL_WIDE_WIDE: int
    GHOSTTY_CELL_WIDE_SPACER_TAIL: int
    GHOSTTY_CELL_WIDE_SPACER_HEAD: int
    GHOSTTY_ROW_DATA_HYPERLINK: int
    GHOSTTY_ROW_DATA_WRAP: int
    GHOSTTY_ROW_DATA_WRAP_CONTINUATION: int

    def ghostty_grid_ref_cell(self, ref: object, out: _Out) -> int: ...

    def ghostty_grid_ref_row(self, ref: object, out: _Out) -> int: ...

    def ghostty_grid_ref_graphemes(
        self, ref: object, buf: _Out, buf_len: int, out_len: _Out
    ) -> int: ...

    def ghostty_grid_ref_hyperlink_uri(
        self, ref: object, buf: _Out, buf_len: int, out_len: _Out
    ) -> int: ...

    def ghostty_cell_get(self, cell: int, data: int, out: _Out) -> int: ...

    def ghostty_row_get(self, row: int, data: int, out: _Out) -> int: ...


@dataclass(frozen=True, slots=True)
class ScreenCell:
    """What one cell holds."""

    width: CellWidth
    text: str  # a space where nothing is written
    target: str  # the OSC 8 link it carries, or empty


@final
class ScreenCells:
    """Read one terminal's cells, reusing the buffers the library fills."""

    _term: Terminal
    _library: _Library
    _ffi: _Ffi
    _value: _Out
    _points: _Out
    _uri: _Out
    _length: _Out
    __slots__ = (
        "_ffi",
        "_length",
        "_library",
        "_points",
        "_term",
        "_uri",
        "_value",
    )

    def __new__(cls, term: Terminal) -> Self:
        self = super().__new__(cls)
        self._term = term
        self._library = cast("_Library", lib)
        self._ffi = cast("_Ffi", ffi)
        self._value = self._ffi.new("uint64_t*")
        self._points = self._ffi.new("uint32_t[]", _CODEPOINTS)
        self._uri = self._ffi.new("uint8_t[]", _URI_BYTES)
        self._length = self._ffi.new("size_t*")
        return self

    @property
    def cols(self) -> int:
        return self._term.size[0]

    @property
    def rows(self) -> int:
        """Rows the screen holds, scrollback included: no read may go past them."""
        return self._term.get("total_rows", "size_t")

    def read(self, col: int, row: int) -> ScreenCell:
        """Return what the cell holds."""
        ref = self._term.ref(col, row, "screen")
        self._library.ghostty_grid_ref_cell(ref, self._value)
        cell = self._value[0]
        wide = self._ffi.new("int*")
        self._library.ghostty_cell_get(cell, self._library.GHOSTTY_CELL_DATA_WIDE, wide)
        return ScreenCell(self._width(wide[0]), self._text(ref), self._target(ref))

    def text(self, first: tuple[int, int], last: tuple[int, int]) -> str:
        """Return the text from one cell through another, soft wraps joined."""
        selection = init_sized("GhosttySelection")
        selection.start = self._term.ref(*first, "screen")[0]
        selection.end = self._term.ref(*last, "screen")[0]
        return self._term.formatted_selection(selection)

    def wraps(self, row: int) -> bool:
        """Return whether the row runs on into the next."""
        return self._row_flag(row, self._library.GHOSTTY_ROW_DATA_WRAP)

    def has_links(self, row: int) -> bool:
        """Return whether any cell of the row may carry an OSC 8 link."""
        return self._row_flag(row, self._library.GHOSTTY_ROW_DATA_HYPERLINK)

    def continues(self, row: int) -> bool:
        """Return whether the row carries on from the one above."""
        return self._row_flag(row, self._library.GHOSTTY_ROW_DATA_WRAP_CONTINUATION)

    def _width(self, wide: int) -> CellWidth:
        if wide == self._library.GHOSTTY_CELL_WIDE_WIDE:
            return "wide"
        if wide == self._library.GHOSTTY_CELL_WIDE_SPACER_TAIL:
            return "tail"
        if wide == self._library.GHOSTTY_CELL_WIDE_SPACER_HEAD:
            return "head"
        return "narrow"

    def _text(self, ref: object) -> str:
        if self._library.ghostty_grid_ref_graphemes(
            ref, self._points, _CODEPOINTS, self._length
        ):
            return _UNHELD
        return "".join(chr(self._points[i]) for i in range(self._length[0])) or " "

    def _target(self, ref: object) -> str:
        if self._library.ghostty_grid_ref_hyperlink_uri(
            ref, self._uri, _URI_BYTES, self._length
        ):
            return _UNHELD
        raw = self._ffi.buffer(self._uri, self._length[0])[:]
        return raw.decode("utf-8", "replace")

    def _row_flag(self, row: int, key: int) -> bool:
        ref = self._term.ref(0, row, "screen")
        self._library.ghostty_grid_ref_row(ref, self._value)
        flag = self._ffi.new("bool*")
        self._library.ghostty_row_get(self._value[0], key, flag)
        return bool(flag[0])
