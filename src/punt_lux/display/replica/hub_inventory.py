"""Immutable connection facts for one live Hub."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self, final

from punt_lux.wire.model.inventory_client import InventoryClient

__all__ = ["HubInventory", "InventoryClient"]


@final
@dataclass(frozen=True, slots=True)
class HubInventory:
    """Keep an older Hub distinguishable from one reporting no clients."""

    transport: str = ""
    available: bool = False
    clients: tuple[InventoryClient, ...] = ()

    def reported(self, clients: tuple[InventoryClient, ...] | None) -> Self:
        """Keep the observed transport independent of the Hub's report."""
        return type(self)(self.transport, clients is not None, clients or ())
