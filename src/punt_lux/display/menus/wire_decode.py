"""Decode a checked wire menu's entries into the entries a menu renders.

Split from :mod:`punt_lux.display.menus.model` (PY-IC-6) — turning wire data
into click-ready :class:`MenuEntry` objects is its own recursion, nesting back
into a menu whenever an entry is itself one, so it needs to build a
``Submenu`` — but importing it here would import ``model.py`` back.
``build_submenu`` breaks the cycle: the caller passes ``Submenu.from_wire`` in
rather than this module reaching for it.
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.menu_click import ClickTarget
from punt_lux.display.menus.wire import WireMenu, WireSeparator
from punt_lux.wire.model import RemoteEventHandlerInvocation

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.display.menus.entries import MenuEntry
    from punt_lux.display.menus.menu_click import MenuHandlers
    from punt_lux.display.menus.wire import WireAction
    from punt_lux.wire.model.identity import HubId

__all__ = ["WireMenuDecoder"]


@final
class WireMenuDecoder:
    """Turns a checked wire menu's entries into click-ready entries.

    Holds what every entry in one decode needs: the click callbacks
    (:class:`MenuHandlers`) and the way to build a nested menu.
    """

    _handlers: MenuHandlers
    _build_submenu: Callable[[WireMenu, MenuHandlers], MenuEntry]
    __slots__ = ("_build_submenu", "_handlers")

    def __new__(
        cls,
        handlers: MenuHandlers,
        build_submenu: Callable[[WireMenu, MenuHandlers], MenuEntry],
    ) -> Self:
        self = super().__new__(cls)
        self._handlers = handlers
        self._build_submenu = build_submenu
        return self

    @staticmethod
    def scoped(handlers: MenuHandlers, hub: HubId | None) -> MenuHandlers:
        """Return *handlers* aimed at *hub*, or as they are when there is none."""
        return handlers if hub is None else replace(handlers, hub=hub)

    def entries(self, menu: WireMenu) -> Iterator[MenuEntry]:
        """Yield entries, recursively building nested client menus."""
        for entry in menu.entries:
            if isinstance(entry, WireMenu):
                yield self._build_submenu(entry, self._handlers)
            elif isinstance(entry, WireSeparator):
                yield MenuSeparator()
            else:
                yield self._wire_item(menu.label, entry)

    def _wire_item(self, menu_label: str, action: WireAction) -> MenuItem:
        """Return the clickable line, ImGui-keyed on its ``(Hub, item id)`` salt."""
        target = action.click_target(menu_label)
        handlers = self.scoped(self._handlers, target.hub)
        return MenuItem(
            action.imgui_label(handlers.hub.wire_token),
            self._invoke(handlers, target),
            shortcut=action.shortcut,
            item_id=target.item_id,
            enabled=action.enabled,
        )

    @staticmethod
    def _invoke(handlers: MenuHandlers, target: ClickTarget) -> Callable[[], None]:
        """Return the action that raises this item's frame, then reports the click.

        The raise runs first and Display-locally, before the Hub is even told
        the click happened — DES-088: only the Display moves a frame.
        """

        def activate() -> None:
            value = {"menu": target.menu_label, "item": target.item_label}
            if room := handlers.click_room():
                value["room"] = room
            if target.frame_id is not None:
                handlers.raise_frame(target.frame_id, handlers.hub)
            handlers.emit(
                RemoteEventHandlerInvocation(
                    element_id=target.item_id,
                    action="menu",
                    ts=time.time(),
                    value=value,
                    hub_token=handlers.hub.wire_token,
                )
            )

        return activate
