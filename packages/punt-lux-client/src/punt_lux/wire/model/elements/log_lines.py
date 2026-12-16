"""LogLines — the immutable, shareable run of lines a log holds."""

from __future__ import annotations

from itertools import chain
from typing import TYPE_CHECKING, Self, cast, final, overload

from punt_lux.wire.model.elements.log_line import LogLine
from punt_lux.wire.model.elements.log_wire import LogWire
from punt_lux.wire.model.patch_value_error import PatchValueError
from punt_lux.wire.model.read_only_wire import BoundedWireList

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["NO_LINES", "LogLines"]


@final
class LogLines:
    """An immutable sequence of ``LogLine`` that a copy shares instead of duplicating.

    The Hub deep-copies an element to validate a patch. A log of tens of thousands
    of lines must not be walked for that, so a copy of ``LogLines`` is the same
    object — safe because no operation changes it: ``appended`` and ``newest``
    return new instances.
    """

    _lines: tuple[LogLine, ...]
    _wire: LogWire
    __slots__ = ("_lines", "_wire")

    def __new__(
        cls, lines: tuple[LogLine, ...] = (), wire: LogWire | None = None
    ) -> Self:
        self = super().__new__(cls)
        self._lines = lines
        self._wire = wire if wire is not None else LogWire()
        return self

    @classmethod
    def from_wire(cls, raw: object, field: str) -> Self:
        """Decode a wire list of lines, one stored line per text line.

        An error names ``field[i]``.

        Raises:
            PatchValueError: ``raw`` is not a list, or an entry is not a valid line.
        """
        if not isinstance(raw, list):
            msg = f"{field} must be a list, got {raw!r}"
            raise PatchValueError(msg)
        items = cast("list[object]", raw)
        return cls(
            tuple(
                chain.from_iterable(
                    LogLine.from_wire(item, f"{field}[{i}]").rows()
                    for i, item in enumerate(items)
                )
            )
        )

    def to_wire(self) -> BoundedWireList:
        """Return the JSON list of lines, shared: callers must not modify it."""
        return self._wire.entries(self._lines)

    def appended(self, more: LogLines) -> LogLines:
        """Return these lines followed by ``more``."""
        wire = self._wire.extended(more._lines)
        return LogLines(self._lines + more._lines, wire)

    def newest(self, count: int) -> LogLines:
        """Return the last ``count`` lines, or all when ``count`` is not positive."""
        if count <= 0 or len(self._lines) <= count:
            return self
        return LogLines(self._lines[-count:], self._wire.trimmed(count))

    def __deepcopy__(self, memo: dict[int, object]) -> Self:
        """Return ``self``: the lines are immutable, so a copy is the same object."""
        _ = memo
        return self

    def __len__(self) -> int:
        return len(self._lines)

    def __iter__(self) -> Iterator[LogLine]:
        return iter(self._lines)

    @overload
    def __getitem__(self, index: int) -> LogLine: ...
    @overload
    def __getitem__(self, index: slice) -> tuple[LogLine, ...]: ...
    def __getitem__(self, index: int | slice) -> LogLine | tuple[LogLine, ...]:
        return self._lines[index]

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, LogLines):
            return NotImplemented
        return self._lines == other._lines

    def __hash__(self) -> int:
        return hash((LogLines, self._lines))

    def __repr__(self) -> str:
        return f"LogLines({len(self._lines)} lines)"


NO_LINES = LogLines()
