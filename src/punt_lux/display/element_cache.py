"""A bounded table of what was worked out for markdown elements, forgettable by id."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Hashable

__all__ = ["ElementCache"]

type ElementKey = tuple[str, ...]


@final
class ElementCache[V]:
    """Remember a value per key whose first part is an element id.

    The oldest entry goes first once ``limit`` is passed. ``forget`` drops every
    entry of the given elements, which is how a scene arriving again for an
    element makes its next paint work things out afresh.
    """

    _items: dict[ElementKey, V]
    _limit: int
    __slots__ = ("_items", "_limit")

    def __new__(cls, limit: int) -> Self:
        self = super().__new__(cls)
        self._items = {}
        self._limit = limit
        return self

    def __contains__(self, key: Hashable) -> bool:
        return key in self._items

    def __getitem__(self, key: ElementKey) -> V:
        return self._items[key]

    def __len__(self) -> int:
        return len(self._items)

    def put(self, key: ElementKey, value: V) -> None:
        """Remember ``value`` under ``key``, dropping the oldest past the limit."""
        self._items[key] = value
        if len(self._items) > self._limit:
            del self._items[next(iter(self._items))]

    def forget(self, elem_ids: frozenset[str]) -> None:
        """Drop everything remembered for ``elem_ids``."""
        for key in [k for k in self._items if k[0] in elem_ids]:
            del self._items[key]
