"""WireElementDicts — the element dicts of an encoded scene, through its child slots.

An encoded scene nests elements only where a container encoder writes them: a
container's ``children``, and each tab's ``children`` under a tab bar's
``tabs``. Every other value is the element's own data (a button's ``publish``
payload, say), never an element, so a walk that follows only these slots never
mistakes an element-shaped payload for an element (DES-111).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["WireElementDicts"]


@final
class WireElementDicts:
    """Walk an encoded element list depth first, by child slot only."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @classmethod
    def walk(cls, entries: object) -> Iterator[dict[str, object]]:
        """Yield every element dict in ``entries`` and its child slots."""
        for node in cls._dicts(entries):
            yield node
            yield from cls.walk(node.get("children"))
            for tab in cls._dicts(node.get("tabs")):
                yield from cls.walk(tab.get("children"))

    @staticmethod
    def _dicts(value: object) -> Iterator[dict[str, object]]:
        """Yield the dicts of ``value`` when it is a list; nothing otherwise."""
        if not isinstance(value, list):
            return
        for item in cast("list[object]", value):
            if isinstance(item, dict):
                yield cast("dict[str, object]", item)
