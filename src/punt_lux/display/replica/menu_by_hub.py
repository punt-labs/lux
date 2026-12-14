"""Pair a Hub-scoped menu store's entries with the Hub that owns each one.

Split from :mod:`punt_lux.display.replica.replicated_menus` (PY-IC-6): flattening
a ``HubScopedStore[tuple[WireMenu, ...]]`` into ``(hub, menu)`` pairs is the one
routing primitive both the agent-defined bar and the ``Projects`` menu need
identically, so it is written once here rather than duplicated per bar.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.menus.wire import WireMenu
    from punt_lux.wire.model.hub_id import HubId
    from punt_lux.wire.model.hub_scoped_store import HubScopedStore

__all__ = ["MenuByHub"]


@final
class MenuByHub:
    """Resolve a scene-less menu click to its one target Hub."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def pairs(
        store: HubScopedStore[tuple[WireMenu, ...]],
    ) -> Iterator[tuple[HubId, WireMenu]]:
        """Yield every entry of ``store``, each menu paired with its owning Hub."""
        for key, menus in store.entries():
            for menu in menus:
                yield key.hub, menu
