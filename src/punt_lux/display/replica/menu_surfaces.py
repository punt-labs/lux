"""Render the same menu model in the application bar and World panel.

Composed out of :class:`MenuReplica <punt_lux.display.replica.menu_replica.MenuReplica>`
so the render-surface concern clusters around its own state, separate from
the replicated menu state (:class:`ReplicatedMenus
<punt_lux.display.replica.replicated_menus.ReplicatedMenus>`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.menus import GuardedMenu, MenuBar, WorldPanel
from punt_lux.display.menus.steady_text import SteadyText

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.menus import MenuModel

__all__ = ["MenuSurfaces"]


@final
class MenuSurfaces:
    """Own the two ImGui surfaces menu state draws through."""

    _bar: GuardedMenu
    _panel: WorldPanel
    _text: SteadyText
    _world: GuardedMenu
    __slots__ = ("_bar", "_panel", "_text", "_world")

    def __new__(cls, *, menu_model: Callable[[], MenuModel]) -> Self:
        self = super().__new__(cls)
        self._bar = GuardedMenu(MenuBar(), menu_model)
        self._panel = WorldPanel()
        self._text = SteadyText()
        self._world = GuardedMenu(self._panel, menu_model)
        return self

    def render_bar(self, imgui: Any) -> None:
        """Render the menu model as the application menu bar."""
        with self._text.holding(imgui):
            self._bar.draw(imgui)

    def render_world_panel(self, imgui: Any) -> None:
        """Render the menu model in the World panel, while open."""
        with self._text.holding(imgui):
            self._world.draw(imgui)

    def check_world_menu_background_click(self, imgui: Any) -> None:
        """Toggle the World panel on a background left click."""
        self._panel.check_background_click(imgui)

    @property
    def world_menu_open(self) -> bool:
        """Return whether the World panel is showing."""
        return self._panel.is_open
