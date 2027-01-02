"""The callback-menu wire message — the Hub-composed session-callback bar.

Kept in its own module so the display-configuration ``menu`` module stays small:
this is the one carrier for the ``Projects`` tree the callback model
introduces, owning its own codec, while ``menu`` imports it, re-exports it, and
registers its codec alongside the agent-bar and theme messages.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from punt_lux.wire.model.frame_header import MAX_MESSAGE_SIZE
from punt_lux.wire.model.inventory_client import InventoryClient

__all__ = ["CallbackMenuMessage"]

# The dial adds its sequence number after message serialization. Reserve
# enough space for the key, punctuation and a 128-bit decimal counter.
_SEQUENCE_SPACE = 64


@dataclass(frozen=True, slots=True)
class CallbackMenuMessage:
    """Replace the Projects menu the display renders.

    The Hub composes one submenu per live session (``{label, items: [{label,
    id}]}``) from the session registry — it owns the grouping because it owns the
    identities and leases — and re-sends the whole set on any change. The display
    replaces its copy and renders each submenu in the bar; a leaf id is a
    ``CallbackInvocation`` menu id, so a click round-trips to the owning session.
    """

    submenus: list[dict[str, Any]]  # [{label, items: [{label, id}]}]
    type: Literal["callback_menu"] = "callback_menu"
    inventory: tuple[InventoryClient, ...] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Render as the wire dict the message registry transports."""
        result: dict[str, Any] = {"type": self.type, "submenus": self.submenus}
        if self.inventory is None:
            return result
        # Match framing's ASCII JSON, including escaping and list separators.
        # An incomplete roster would falsely report departures. Omit the entire
        # optional field on overflow, preserving the authoritative menus.
        remaining = MAX_MESSAGE_SIZE - _SEQUENCE_SPACE - len(json.dumps(result))
        remaining -= len(', "inventory": []')
        if remaining < 0:
            return result
        rows: list[dict[str, object]] = []
        for client in self.inventory:
            row = client.to_dict()
            remaining -= len(json.dumps(row)) + (2 if rows else 0)
            if remaining < 0:
                return result
            rows.append(row)
        result["inventory"] = rows
        return result

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> CallbackMenuMessage:
        """Rebuild from the wire dict.

        The Hub composes these submenus and re-sends the whole set, so the decode
        trusts the wire like the sibling menu codec rather than re-filtering it.
        """
        if "inventory" not in d:
            return cls(submenus=d.get("submenus", []))
        return cls(
            submenus=d.get("submenus", []),
            inventory=InventoryClient.decode_all(d["inventory"]),
        )
