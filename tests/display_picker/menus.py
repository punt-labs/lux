"""Terminal menu payloads as a Hub sends them, for the picker's tests."""

from __future__ import annotations

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.session_callback import MenuLeaf
from punt_lux.wire.model.top_menu import TopMenu
from punt_lux.wire.stream.launcher_callback import LauncherCallback

__all__ = ["HUB", "item_id", "services"]

HUB = HubId("hub.example.com", 4242)


def item_id(host: str, callback: str) -> str:
    """Return the leaf id ``host``'s terminal service registers ``callback`` under."""
    return MenuLeaf("callback", ConnectionId(f"term-{host}"), callback).wire_id


def _service(host: str, launchers: tuple[str, ...]) -> dict[str, object]:
    entries = [(LauncherCallback().callback_id, "New terminal")]
    entries += [(LauncherCallback(name).callback_id, name) for name in launchers]
    terminals = {
        "label": "Terminals",
        "host": host,
        "items": [
            {"id": item_id(host, callback), "label": label}
            for callback, label in entries
        ],
    }
    return {
        "label": host,
        "project": TopMenu.host_identity(host),
        "base": host,
        "items": [terminals],
    }


def services(**hosts: tuple[str, ...]) -> list[object]:
    """Return the Services menu with a terminal service per host, in that order."""
    if not hosts:
        return []
    items = [_service(host, launchers) for host, launchers in hosts.items()]
    return [{"label": "Services", "items": items}]
