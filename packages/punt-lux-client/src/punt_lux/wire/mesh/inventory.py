"""Compare immutable board rows within one Room, origin and snapshot round."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from hashlib import sha256
from itertools import batched, islice
from typing import ClassVar, Literal, Protocol, Self, cast, final, runtime_checkable

import rfc8785

PAGE_SIZE = 128
_MAX_SEQUENCE = 2**63 - 1
_MAX_ROW_BYTES = 4 * 1024 * 1024
type _Json = str | int | float | bool | list[_Json] | dict[str, _Json] | None


@runtime_checkable
class InventoryValue(Protocol):
    """Describe a JSON value exchanged during inventory comparison."""

    TYPE: ClassVar[str]

    def to_dict(self) -> dict[str, object]:
        """Encode the value as a JSON object."""
        ...

    @classmethod
    def from_dict(cls, data: object) -> Self:
        """Decode a JSON value or raise ValueError."""
        ...


def _fields(data: object, *names: str) -> dict[str, object]:
    if not isinstance(data, dict) or data.keys() != set(names):
        raise ValueError("invalid inventory fields")
    return cast("dict[str, object]", data)


def _number(value: object, minimum: int) -> int:
    if type(value) is not int or not minimum <= value <= _MAX_SEQUENCE:
        raise ValueError("invalid inventory number")
    return value


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.encode()) > 256:
        raise ValueError("invalid inventory identifier")
    return value


@final
@dataclass(frozen=True, slots=True)
class InventoryScope:
    """Bind each page to the same placement namespace and comparison."""

    TYPE: ClassVar[str] = "inventory_scope"
    layout_id: str
    room_id: str
    origin: str
    round_id: str

    def __post_init__(self) -> None:
        for value in (self.layout_id, self.room_id, self.origin, self.round_id):
            _identifier(value)

    def to_dict(self) -> dict[str, object]:
        """Encode all four scope identifiers."""
        return {
            "layout_id": self.layout_id,
            "room_id": self.room_id,
            "origin": self.origin,
            "round_id": self.round_id,
        }

    @classmethod
    def from_dict(cls, data: object) -> Self:
        """Decode a scope or raise ValueError for missing or invalid IDs."""
        names = ("layout_id", "room_id", "origin", "round_id")
        fields = _fields(data, *names)
        return cls(*(_identifier(fields[name]) for name in names))


@final
@dataclass(frozen=True, slots=True)
class InventoryEntry:
    """Identify a stored sequence and the content committed under that ID."""

    TYPE: ClassVar[str] = "inventory_entry"
    sequence: int
    digest: str

    def __post_init__(self) -> None:
        _number(self.sequence, 1)
        if not re.fullmatch("[0-9a-f]{64}", _identifier(self.digest)):
            raise ValueError("invalid inventory digest")

    @classmethod
    def from_row(cls, sequence: int, row: Mapping[str, object]) -> Self:
        """Hash the complete immutable row as RFC 8785 canonical JSON.

        Raises:
            ValueError: The sequence is invalid, the row cannot be encoded
                canonically, or its canonical representation exceeds 4 MiB.
        """
        # The encoder validates nested JSON values as it canonicalizes them.
        content = rfc8785.dumps(cast("dict[str, _Json]", dict(row)))
        if len(content) > _MAX_ROW_BYTES:
            raise ValueError("canonical board row exceeds 4 MiB")
        return cls(sequence, sha256(content).hexdigest())

    def to_dict(self) -> dict[str, object]:
        """Encode the sequence and lowercase SHA-256 digest."""
        return {"sequence": self.sequence, "digest": self.digest}

    @classmethod
    def from_dict(cls, data: object) -> Self:
        """Decode one entry or raise ValueError for invalid content."""
        fields = _fields(data, "sequence", "digest")
        return cls(_number(fields["sequence"], 1), _identifier(fields["digest"]))

    @classmethod
    def validate_order(cls, entries: Iterable[Self]) -> None:
        """Reject malformed, duplicate and out-of-order entries."""
        for _ in cls.ordered(entries):
            pass

    @classmethod
    def ordered(cls, entries: Iterable[Self]) -> Iterator[Self]:
        """Yield entries in source order, raising ValueError at the first violation."""
        previous = 0
        for entry in entries:
            if type(entry) is not cls or entry.sequence <= previous:
                raise ValueError("inventory sequences must increase")
            previous = entry.sequence
            yield entry


@final
@dataclass(frozen=True, slots=True)
class InventoryPage:
    """Carry a numbered section of one fixed snapshot, starting at zero."""

    TYPE: ClassVar[str] = "inventory"
    scope: InventoryScope
    index: int
    entries: tuple[InventoryEntry, ...]
    final: bool

    def __post_init__(self) -> None:
        _number(self.index, 0)
        if type(self.scope) is not InventoryScope or type(self.final) is not bool:
            raise ValueError("invalid inventory envelope")
        if type(self.entries) is not tuple or len(self.entries) > PAGE_SIZE:
            raise ValueError("invalid inventory page size")
        if not self.entries and (self.index or not self.final):
            raise ValueError("only an empty snapshot has an empty page")
        InventoryEntry.validate_order(self.entries)

    def check_position(self, scope: InventoryScope, index: int, previous: int) -> None:
        """Reject a page that cannot follow the last accepted sequence."""
        if self.scope != scope or self.index != index:
            raise ValueError("unexpected inventory page")
        if self.entries and self.entries[0].sequence <= previous:
            raise ValueError("overlapping inventory pages")

    def to_dict(self) -> dict[str, object]:
        """Encode one bounded message."""
        return {
            "type": self.TYPE,
            "scope": self.scope.to_dict(),
            "index": self.index,
            "entries": [entry.to_dict() for entry in self.entries],
            "final": self.final,
        }

    @classmethod
    def from_dict(cls, data: object) -> Self:
        """Reject malformed or oversized messages with ValueError."""
        fields = _fields(data, "type", "scope", "index", "entries", "final")
        items, last = fields["entries"], fields["final"]
        if fields["type"] != cls.TYPE or not isinstance(last, bool):
            raise ValueError("invalid inventory envelope")
        if not isinstance(items, list):
            raise ValueError("invalid inventory entries")
        raw = cast("list[object]", items)
        if len(raw) > PAGE_SIZE:
            raise ValueError("invalid inventory page size")
        entries = tuple(InventoryEntry.from_dict(item) for item in raw)
        return cls(
            InventoryScope.from_dict(fields["scope"]),
            _number(fields["index"], 0),
            entries,
            last,
        )


@final
@dataclass(frozen=True, slots=True)
class InventoryDelta:
    """List up to one page of differences from the local Hub's perspective."""

    send: tuple[int, ...]
    request: tuple[int, ...]


type _Difference = tuple[Literal["send", "request"], int]
type _EntrySource = Callable[[], Iterator[InventoryEntry]]


@final
class InventorySnapshot:
    """Compare a frozen local inventory or a pinned read with a peer stream."""

    _scope: InventoryScope
    _source: _EntrySource

    def __new__(cls, scope: InventoryScope, entries: Iterable[InventoryEntry]) -> Self:
        self = cls._allocate(scope)
        frozen = tuple(InventoryEntry.ordered(entries))
        self._source = frozen.__iter__
        return self

    @classmethod
    def from_source(cls, scope: InventoryScope, factory: _EntrySource) -> Self:
        """Stream entries from an externally pinned database read snapshot.

        Keep the same read snapshot open until all page and comparison
        iterators finish. Each call to factory must return a fresh iterator
        over that scope in ascending sequence order. Invalid entries raise
        ValueError during iteration and invalidate the round.
        """
        self = cls._allocate(scope)
        if not callable(factory):
            raise ValueError("invalid inventory factory")
        self._source = lambda: InventoryEntry.ordered(factory())
        return self

    @classmethod
    def _allocate(cls, scope: InventoryScope) -> Self:
        if type(scope) is not InventoryScope:
            raise ValueError("invalid inventory scope")
        self = super().__new__(cls)
        self._scope = scope
        return self

    def pages(self) -> Iterator[InventoryPage]:
        """Read one page plus one entry to identify the terminal page."""
        entries = self._source()
        page = tuple(islice(entries, PAGE_SIZE))
        index = 0
        for first in entries:
            yield InventoryPage(self._scope, index, page, final=False)
            page = (first, *islice(entries, PAGE_SIZE - 1))
            index += 1
        yield InventoryPage(self._scope, index, page, final=True)

    def compare(self, peer_pages: Iterable[InventoryPage]) -> Iterator[InventoryDelta]:
        """Yield only differences. Successful exhaustion without yields means equality.

        Raises:
            ValueError: The peer stream is incomplete, out of order, out of
                scope or conflicts with a committed row. Abort the round.
        """
        for batch in batched(self._differences(peer_pages), PAGE_SIZE, strict=False):
            yield InventoryDelta(
                tuple(n for action, n in batch if action == "send"),
                tuple(n for action, n in batch if action == "request"),
            )

    def _differences(self, pages: Iterable[InventoryPage]) -> Iterator[_Difference]:
        local = self._source()
        current = next(local, None)
        for remote in self._peer_entries(pages):
            while current and current.sequence < remote.sequence:
                yield "send", current.sequence
                current = next(local, None)
            if not current or current.sequence > remote.sequence:
                yield "request", remote.sequence
            elif current.digest != remote.digest:
                raise ValueError("conflicting immutable row digest")
            else:
                current = next(local, None)
        while current:
            yield "send", current.sequence
            current = next(local, None)

    def _peer_entries(self, pages: Iterable[InventoryPage]) -> Iterator[InventoryEntry]:
        previous = 0
        finished = False
        for index, page in enumerate(pages):
            if finished:
                raise ValueError("inventory page after end")
            page.check_position(self._scope, index, previous)
            if page.entries:
                previous = page.entries[-1].sequence
            yield from page.entries
            finished = page.final
        if not finished:
            raise ValueError("incomplete inventory")
