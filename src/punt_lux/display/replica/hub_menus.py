"""HubMenus: both menu bars' menus, each paired with the Hub that sent it."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from punt_lux.display.menus.wire import WireMenu
    from punt_lux.display.replica.settled_titles import SettledTitles
    from punt_lux.wire.model.hub_id import HubId

__all__ = ["HubMenus"]


class HubMenus(NamedTuple):
    """The Projects and agent-bar menus, each with its sending Hub, and the titles."""

    projects: list[tuple[HubId, WireMenu]]
    agent: list[tuple[HubId, WireMenu]]
    titles: SettledTitles
