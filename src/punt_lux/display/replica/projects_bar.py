"""ProjectsBar: the composed Projects tree as clickable menus, decoded once per tree."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus import Submenu
from punt_lux.display.menus.menu_click import MenuHandlers
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.menus.wire import WireMenu

__all__ = ["ProjectsBar"]


@final
class ProjectsBar:
    """Decode a composed tree into menus, and keep them until the tree is replaced."""

    _handlers: MenuHandlers
    _tree: tuple[WireMenu, ...]
    _sections: tuple[Submenu, ...]
    __slots__ = ("_handlers", "_sections", "_tree")

    def __new__(
        cls,
        emit_event: Callable[..., None],
        on_raise_frame: Callable[[str, HubId], None],
        click_room: Callable[[], str] = str,
    ) -> Self:
        self = super().__new__(cls)
        # Every line of a composed tree names its own Hub; this one is only the default.
        self._handlers = MenuHandlers(
            emit_event, on_raise_frame, HubId.stub(), click_room
        )
        self._tree = ()
        self._sections = ()
        return self

    def sections(self, tree: tuple[WireMenu, ...]) -> tuple[Submenu, ...]:
        """Return *tree* as menus; decoded again only when *tree* is a new one."""
        if tree is not self._tree:
            self._sections = tuple(Submenu.from_wire(m, self._handlers) for m in tree)
            self._tree = tree
        return self._sections
