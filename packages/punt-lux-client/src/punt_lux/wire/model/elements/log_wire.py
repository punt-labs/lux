"""LogWire — the encoded wire list of log lines, built once, extended cheaply."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.read_only_wire import BoundedWireList, FrozenWireEntry

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.log_line import LogLine

__all__ = ["LogWire"]


@final
class LogWire:
    """The memoised JSON list for a ``LogLines``.

    It is encoded on first use. ``extended`` and ``trimmed`` derive the next run's
    wire from this one when it has been encoded, so growing a log re-encodes only
    the new lines.
    """

    _entries: BoundedWireList | None  # PY-TS-14 OK: absent until first encoded
    __slots__ = ("_entries",)

    def __new__(cls, entries: BoundedWireList | None = None) -> Self:
        self = super().__new__(cls)
        self._entries = entries
        return self

    def entries(self, lines: tuple[LogLine, ...]) -> BoundedWireList:
        """Return the encoded ``lines``, encoding them on first use."""
        if self._entries is None:
            self._entries = BoundedWireList(
                FrozenWireEntry(line.to_dict()) for line in lines
            )
        return self._entries

    def extended(self, added: tuple[LogLine, ...]) -> LogWire:
        """Return the wire for these lines followed by ``added``."""
        if self._entries is None:
            return LogWire()
        more = [FrozenWireEntry(line.to_dict()) for line in added]
        return LogWire(BoundedWireList([*self._entries, *more]))

    def trimmed(self, count: int) -> LogWire:
        """Return the wire for only the last ``count`` lines."""
        if self._entries is None:
            return LogWire()
        return LogWire(BoundedWireList(self._entries[-count:]))
