"""Keep agent and callback menus scoped by Hub.

Composed out of ``MenuReplica``, which also holds the two render surfaces as a separate
collaborator.
"""

from __future__ import annotations

from functools import partial
from itertools import chain, starmap
from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.menus.inventory import MenuInventory
from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.replica.hub_menus import HubMenus
from punt_lux.display.replica.menu_by_hub import MenuByHub
from punt_lux.display.replica.menu_stats import MenuStats
from punt_lux.display.replica.project_titles import ProjectTitles
from punt_lux.wire.model.identity import HubId, HubScopedKey, HubScopedStore

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.replica.settled_titles import SettledTitles

__all__ = ["ReplicatedMenus"]

# One submenu list per Hub -- the disambiguator two Hubs need, both bars alike.
_AGENT_MENUS_LOCAL = "agent_menus"
_CALLBACK_MENUS_LOCAL = "callback_menus"

# replace_callback_menus's own-Hub default; production dispatch always
# resolves and passes the sender's real HubId.
_NO_HUB = HubId.stub()


def _retitled(titles: SettledTitles, hub: HubId, menu: WireMenu) -> WireMenu:
    """Return *menu* with its submenus under their settled titles."""
    return menu.retitled(titles.of(hub, menu))


@final
class ReplicatedMenus:
    """Own the agent-defined and Projects menu bars, both Hub-scoped."""

    _agent_menus: HubScopedStore[tuple[WireMenu, ...]]
    _callback_menus: HubScopedStore[tuple[WireMenu, ...]]
    _titles: ProjectTitles
    __slots__ = ("_agent_menus", "_callback_menus", "_titles")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._agent_menus = HubScopedStore()
        self._callback_menus = HubScopedStore()
        self._titles = ProjectTitles()
        return self

    @property
    def agent_menus(self) -> tuple[WireMenu, ...]:
        """Return the concatenated agent menus from all live Hubs."""
        return tuple(chain.from_iterable(self._agent_menus.values()))

    def replace_agent_menus(
        self, payloads: Sequence[object], hub: HubId = _NO_HUB
    ) -> None:
        """Take one Hub's agent bar; drops malformed menus. Defaults to a stub."""
        menus = WireMenu.accepted(payloads, origin="agent_menus")
        self._agent_menus.put(HubScopedKey(hub, _AGENT_MENUS_LOCAL), menus)

    @property
    def callback_menus(self) -> tuple[WireMenu, ...]:
        """Every live Hub's ``Projects`` menu, concatenated (not replaced)."""
        return tuple(chain.from_iterable(self._callback_menus.values()))

    def replace_callback_menus(
        self, payloads: Sequence[object], hub: HubId = _NO_HUB
    ) -> None:
        """Take one Hub's ``Projects`` submenus; ``hub`` defaults to a stub."""
        menus = WireMenu.accepted(payloads, origin="callback_menus")
        self._callback_menus.put(HubScopedKey(hub, _CALLBACK_MENUS_LOCAL), menus)
        self._titles.arrived(hub, menus)
        self._titles.refresh(MenuByHub.pairs(self._callback_menus))

    def inventory_report(self, **_kwargs: object) -> dict[str, Any]:
        """Every menu line held, as the ``list_menus`` query reports it.

        The Projects menus are reported under the titles the bar shows.
        """
        pairs = MenuByHub.pairs(self._callback_menus)
        settled = starmap(partial(_retitled, self._titles.settled), pairs)
        return MenuInventory.of(
            [("agent", self.agent_menus), ("session", list(settled))]
        ).to_report()

    def menus_by_hub(self) -> HubMenus:
        """Return each bar's menus paired with the Hub that sent them."""
        return HubMenus(
            list(MenuByHub.pairs(self._callback_menus)),
            list(MenuByHub.pairs(self._agent_menus)),
            self._titles.settled,
        )

    def forget_hub(self, hub: HubId) -> None:
        """Retire a departed Hub's agent and callback menus -- no stale entry."""
        self._agent_menus.drop_hub(hub)
        self._callback_menus.drop_hub(hub)
        self._titles.forget(hub)
        self._titles.refresh(MenuByHub.pairs(self._callback_menus))

    @property
    def stats(self) -> MenuStats:
        """This replica's live menu counts, for diagnostics."""
        hub_count = len(self._agent_menus.hubs() | self._callback_menus.hubs())
        return MenuStats.compute(self.agent_menus, self.callback_menus, hub_count)
