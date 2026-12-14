"""HubMenuDecoder: turn each Hub's replicated menus into clickable menus.

A click on a menu entry must route back to the Hub that sent it, so every menu is
decoded with the handlers of its own Hub. The titles of the project submenus were
settled when each Hub's menu arrived (:class:`ProjectTitles`); decoding only
applies them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus import Submenu
from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.menus.menu_click import MenuHandlers

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.menus.wire import WireMenu
    from punt_lux.display.replica.project_titles import ProjectTitles
    from punt_lux.wire.model.identity import HubId

__all__ = ["HubMenuDecoder"]


@final
class HubMenuDecoder:
    """Decode menus with the click handlers of the Hub that sent each one."""

    _emit_event: Callable[..., None]
    _on_raise_frame: Callable[[str, HubId], None]
    __slots__ = ("_emit_event", "_on_raise_frame")

    def __new__(
        cls,
        emit_event: Callable[..., None],
        on_raise_frame: Callable[[str, HubId], None],
    ) -> Self:
        self = super().__new__(cls)
        self._emit_event = emit_event
        self._on_raise_frame = on_raise_frame
        return self

    def agent(self, pairs: list[tuple[HubId, WireMenu]]) -> list[Submenu]:
        """Decode each Hub's agent-bar menus."""
        return [self._decoded(hub, menu) for hub, menu in pairs]

    def projects(
        self, pairs: list[tuple[HubId, WireMenu]], titles: ProjectTitles
    ) -> list[Submenu]:
        """Decode every Hub's Projects menu, each submenu under its settled title."""
        return [
            self._decoded(hub, menu).retitled(
                map(MenuHiddenId.guarded, titles.of(hub, menu))
            )
            for hub, menu in pairs
        ]

    def _decoded(self, hub: HubId, menu: WireMenu) -> Submenu:
        return Submenu.from_wire(
            menu, MenuHandlers(self._emit_event, self._on_raise_frame, hub)
        )
