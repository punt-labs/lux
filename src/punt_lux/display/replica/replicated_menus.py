"""Keep agent and callback menus scoped by Hub.

Composed out of ``MenuReplica``, which also holds the two render surfaces as a separate
collaborator.
"""

from __future__ import annotations

from itertools import chain
from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.menus.inventory import MenuInventory
from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.replica.menu_by_hub import MenuByHub
from punt_lux.display.replica.menu_stats import MenuStats
from punt_lux.display.replica.projects_tree import ProjectsTree
from punt_lux.wire.model.identity import HubId, HubScopedKey, HubScopedStore

if TYPE_CHECKING:
    from collections.abc import Sequence


__all__ = ["ReplicatedMenus"]

# One submenu list per Hub -- the disambiguator two Hubs need, both bars alike.
_AGENT_MENUS_LOCAL = "agent_menus"

# replace_callback_menus's own-Hub default; production dispatch always
# resolves and passes the sender's real HubId.
_NO_HUB = HubId.stub()


@final
class ReplicatedMenus:
    """Own the agent-defined and Projects menu bars, both Hub-scoped."""

    _agent_menus: HubScopedStore[tuple[WireMenu, ...]]
    _projects: ProjectsTree
    __slots__ = ("_agent_menus", "_projects")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._agent_menus = HubScopedStore()
        self._projects = ProjectsTree()
        return self

    @property
    def agent_menus(self) -> tuple[WireMenu, ...]:
        """Return the concatenated agent menus from all live Hubs."""
        return tuple(chain.from_iterable(self._agent_menus.values()))

    def replace_agent_menus(
        self, payloads: Sequence[object], hub: HubId = _NO_HUB
    ) -> None:
        """Take one Hub's agent bar; drops malformed menus. Defaults to a stub."""
        menus = WireMenu.accepted(payloads, origin="agent_menus", hub=hub)
        self._agent_menus.put(HubScopedKey(hub, _AGENT_MENUS_LOCAL), menus)

    def replace_callback_menus(
        self, payloads: Sequence[object], hub: HubId = _NO_HUB
    ) -> None:
        """Take one Hub's ``Projects`` submenus; ``hub`` defaults to a stub."""
        self._projects.replace(payloads, hub)

    @property
    def callback_menus(self) -> tuple[WireMenu, ...]:
        """Return the composed ``Projects`` menu, the same tuple until a Hub changes."""
        return self._projects.menus

    def inventory_report(self, **_kwargs: object) -> dict[str, Any]:
        """Every menu line held, as the ``list_menus`` query reports it.

        The Projects menu is the very tree the bar draws.
        """
        agent = tuple(chain.from_iterable(self._agent_menus.values()))
        return MenuInventory.of(
            [("agent", agent), ("session", self._projects.menus)]
        ).to_report()

    def agent_by_hub(self) -> list[tuple[HubId, WireMenu]]:
        """Return each agent-bar menu paired with the Hub that sent it."""
        return list(MenuByHub.pairs(self._agent_menus))

    def forget_hub(self, hub: HubId) -> None:
        """Retire a departed Hub's agent and callback menus -- no stale entry."""
        self._agent_menus.drop_hub(hub)
        self._projects.forget(hub)

    @property
    def stats(self) -> MenuStats:
        """This replica's live menu counts, for diagnostics."""
        hub_count = len(self._agent_menus.hubs() | self._projects.hubs)
        agent = tuple(chain.from_iterable(self._agent_menus.values()))
        return MenuStats.compute(agent, self._projects.menus, hub_count)
