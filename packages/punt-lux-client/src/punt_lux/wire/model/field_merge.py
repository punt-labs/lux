"""FieldMerge — how two same-element field sets in one update batch combine."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, cast, final

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["FieldMerge"]


@final
class FieldMerge:
    """The rule for merging a later field set into an earlier one.

    A field replaces its earlier value, except an ``append_*`` field holding a
    list, which adds to the earlier list: two appends to one element in one batch
    both land, in order.
    """

    APPEND_PREFIX: ClassVar[str] = "append_"
    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def merge(self, target: dict[str, object], later: Mapping[str, object]) -> None:
        """Merge ``later`` into ``target`` in place."""
        for key, value in later.items():
            target[key] = self._combined(key, target.get(key), value)

    def _combined(self, key: str, earlier: object, value: object) -> object:
        """Return the value ``key`` takes after ``value`` follows ``earlier``."""
        if self._accumulates(key, earlier, value):
            return [*cast("list[object]", earlier), *cast("list[object]", value)]
        return value

    def _accumulates(self, key: str, earlier: object, value: object) -> bool:
        """Return whether ``value`` adds to ``earlier`` rather than replacing it."""
        return (
            key.startswith(self.APPEND_PREFIX)
            and isinstance(earlier, list)
            and isinstance(value, list)
        )
