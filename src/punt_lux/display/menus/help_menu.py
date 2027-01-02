"""The Display's Help panels and running version."""

from __future__ import annotations

from importlib.metadata import version
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.model import Submenu

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["HelpMenu"]


@final
class HelpMenu:
    """Build Help from the commands that open its windows."""

    _VERSION: ClassVar[str] = version("punt-lux")

    _on_open_keys: Callable[[], None]
    _on_open_performance: Callable[[], None]
    _on_open_connections: Callable[[], None]
    __slots__ = ("_on_open_connections", "_on_open_keys", "_on_open_performance")

    def __new__(
        cls,
        on_open_keys: Callable[[], None],
        on_open_performance: Callable[[], None],
        on_open_connections: Callable[[], None],
    ) -> Self:
        self = super().__new__(cls)
        self._on_open_keys = on_open_keys
        self._on_open_performance = on_open_performance
        self._on_open_connections = on_open_connections
        return self

    def section(self) -> Submenu:
        """List the panels in order above the running version."""
        return Submenu(
            "Help",
            [
                MenuItem("Keyboard shortcuts", self._on_open_keys),
                MenuItem("Display performance", self._on_open_performance),
                MenuItem("Hub connections", self._on_open_connections),
                MenuSeparator(),
                MenuItem.caption(f"Lux v{self._VERSION}"),
            ],
        )
