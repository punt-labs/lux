"""MachineLead: which machine a flat menu's commands name, while two machines show.

A submenu carries its machine in its title (DES-116). A flat menu, such as
``Terminals`` where the terminal daemon's commands sit directly under the menu
(DES-117), has no title to carry it, so each command leads with its machine, as
``mac :: New terminal``, exactly while two or more machines offer commands there.
One machine keeps the bare label.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.top_menu import TopMenu

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.display.menus.wire import WireMenu
    from punt_lux.wire.model.hub_id import HubId

__all__ = ["MachineLead"]


@final
class MachineLead:
    """The machines offering flat commands, and the lead each command takes."""

    _machines: frozenset[str]
    __slots__ = ("_machines",)

    def __new__(cls, sent: Iterable[tuple[HubId, WireMenu]]) -> Self:
        self = super().__new__(cls)
        self._machines = frozenset(
            hub.hostname for hub, top in sent if cls._is_flat(top)
        )
        return self

    def applied(self, hub: HubId, top: WireMenu) -> WireMenu:
        """Return *top*, its commands led by *hub*'s machine when it needs one."""
        if len(self._machines) > 1 and self._is_flat(top):
            return top.with_lines_led_by(hub.hostname)
        return top

    @staticmethod
    def _is_flat(top: WireMenu) -> bool:
        """Return whether *top* holds commands directly, with no submenu between."""
        return not TopMenu.of_label(top.label).nests_clients
