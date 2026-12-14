"""HubMenuDecoder: turn each Hub's replicated menus into clickable menus.

A click on a menu entry must route back to the Hub that sent it, so every menu is
decoded with the handlers of its own Hub. With more than one Hub connected, each
project submenu also says which machine it is on (DES-103 decision 4).
"""

from __future__ import annotations

from itertools import chain
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus import Submenu
from punt_lux.display.menus.menu_click import MenuHandlers
from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.menus.wire import WireMenu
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

    def projects(self, pairs: list[tuple[HubId, WireMenu]]) -> list[Submenu]:
        """Decode every Hub's Projects menu and title its submenus for one bar.

        Machines are named once the clients declare more than one, counted across
        every Hub; a Hub's own name never stands in for one. Submenus that would
        read the same, such as one checkout served by two Hubs, are numbered so a
        stale twin shows rather than hides behind an identical title.
        """
        menus = [self._decoded(hub, menu) for hub, menu in pairs]
        titles = iter(self._numbered_titles(self._submenus_of(menus)))
        return [menu.retitled(titles) for menu in menus]

    @staticmethod
    def _submenus_of(menus: list[Submenu]) -> list[Submenu]:
        """Return every submenu nested directly under *menus*, in bar order."""
        entries = chain.from_iterable(menu.entries for menu in menus)
        return [e for e in entries if isinstance(e, Submenu)]

    @classmethod
    def _numbered_titles(cls, nested: list[Submenu]) -> list[str]:
        """Return each submenu's final title: machine-led if several, then numbered."""
        named = cls._several_machines(nested)
        names = MenuNames[int]()
        for index, sub in enumerate(nested):
            names.take(index, cls._base_title(sub, named=named))
        held = names.labels()
        return [held[index] for index in range(len(nested))]

    @staticmethod
    def _several_machines(nested: list[Submenu]) -> bool:
        """Return whether the submenus declare more than one machine between them."""
        return len({e.host for e in nested} - {""}) > 1

    @staticmethod
    def _base_title(sub: Submenu, *, named: bool) -> str:
        """Return *sub*'s title before numbering, led by its machine if named."""
        return f"{sub.host} :: {sub.label}" if named and sub.host else sub.label

    def _decoded(self, hub: HubId, menu: WireMenu) -> Submenu:
        return Submenu.from_wire(
            menu, MenuHandlers(self._emit_event, self._on_raise_frame, hub)
        )
