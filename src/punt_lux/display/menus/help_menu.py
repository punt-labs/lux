"""The Help menu: the Keys and Performance windows, and the display's version."""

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
    """Build the Help menu from the commands that open its two windows."""

    _VERSION: ClassVar[str] = version("punt-lux")

    _on_open_keys: Callable[[], None]
    _on_open_performance: Callable[[], None]
    __slots__ = ("_on_open_keys", "_on_open_performance")

    def __new__(
        cls, on_open_keys: Callable[[], None], on_open_performance: Callable[[], None]
    ) -> Self:
        self = super().__new__(cls)
        self._on_open_keys = on_open_keys
        self._on_open_performance = on_open_performance
        return self

    def section(self) -> Submenu:
        """Return Help: Keys and Performance above a rule and the running version."""
        return Submenu(
            "Help",
            [
                MenuItem("Keys…", self._on_open_keys),
                MenuItem("Performance…", self._on_open_performance),
                MenuSeparator(),
                MenuItem.caption(f"Lux v{self._VERSION}"),
            ],
        )
