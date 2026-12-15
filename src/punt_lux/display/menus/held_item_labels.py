"""HeldItemLabels: the number each listed command holds, kept between rebuilds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.distinct_text import DistinctText

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.menus.wire import WireAction

__all__ = ["HeldItemLabels"]

# Where a command sits in the tree, then which Hub's command it is.
type _Key = tuple[object, ...]


@final
class HeldItemLabels:
    """Numbers the commands of a menu, and lets a listed command keep its number.

    A command is told apart by the menu it sits in, its Hub and its item id, never
    by what it reads. One that was numbered on the previous pass and still reads
    the same keeps that number; a newcomer takes the lowest number that makes it
    read unlike every command kept or later reserved. So an older Hub adding a
    command that reads like a listed one never takes the plain label away from it.
    The commands numbered in this pass are what the next pass holds.
    """

    _held: dict[_Key, tuple[str, int]]
    _kept: dict[_Key, tuple[str, int]]
    __slots__ = ("_held", "_kept")

    def __new__(cls, held: dict[_Key, tuple[str, int]] | None = None) -> Self:
        self = super().__new__(cls)
        self._held = held or {}
        self._kept = {}
        return self

    @property
    def kept(self) -> dict[_Key, tuple[str, int]]:
        """Return what this pass numbered: the commands the next pass holds."""
        return self._kept

    def numbered(
        self, path: tuple[object, ...], actions: Sequence[WireAction]
    ) -> list[int]:
        """Return each command's ordinal in the menu at *path*, oldest first."""
        keys = [(path, *action.held_key) for action in actions]
        holders = self._holders(keys, actions)
        text = DistinctText(
            a.label for a, held in zip(actions, holders, strict=True) if held is None
        )
        for held in holders:
            if held is not None:
                text.hold(DistinctText.shown(*held))
        ordinals = [
            text.take(action.label) if held is None else held[1]
            for action, held in zip(actions, holders, strict=True)
        ]
        for key, action, ordinal in zip(keys, actions, ordinals, strict=True):
            self._kept[key] = (action.label, ordinal)
        return ordinals

    def _holders(
        self, keys: Sequence[_Key], actions: Sequence[WireAction]
    ) -> list[tuple[str, int] | None]:
        """Return the label and number each command already holds, or none."""
        seen: set[_Key] = set()
        holders: list[tuple[str, int] | None] = []
        for key, action in zip(keys, actions, strict=True):
            held = self._held.get(key)
            first = key not in seen
            seen.add(key)
            holders.append(held if first and held and held[0] == action.label else None)
        return holders
