"""The menus the display owns: Lux, Frames, and Help.

These are the display's own commands — the theme, the window, the frames, the
version it is running — as against the menus the Hub replicates to it. They are
built here rather than in the manager so that holding replicated state and
offering the display's own commands are two objects with one job each: this one
knows nothing about the Hub, and the manager knows nothing about opacity presets.

The Frames menu is :class:`~punt_lux.display.menus.windows_menu.WindowsMenu`'s,
composed here alongside the other two. Where a frame sits has nothing to do
with the theme it is painted in, so the two are not one object. The same goes
for the Help menu, which is :class:`~punt_lux.display.menus.help_menu.HelpMenu`'s,
and Lux > Fonts, :class:`~punt_lux.display.menus.fonts_menu.FontsMenu`'s.

Every item reads live state at the moment the menu is composed, so a preset shows
as in effect according to how the display is right now rather than how it was
when the manager was built.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.keys.chord import Platform
from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.fonts_menu import FontsMenu
from punt_lux.display.menus.model import Submenu
from punt_lux.display.menus.windows_menu import WindowsMenu

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from punt_lux.display.menus.help_menu import HelpMenu
    from punt_lux.display.menus.window_preferences import (
        NamedTheme,
        WindowPreferences,
    )
    from punt_lux.display.menus.windows_menu import MenuRooms
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.tiled_frames import TiledFrames
    from punt_lux.display.window_chrome import WindowChromeCommands
    from punt_lux.wire.model.identity import HubId

__all__ = ["OwnMenus"]

_OPACITY_PRESETS = (25, 50, 75, 100)
# An opacity preset reads as the current one when it is within half a step.
_OPACITY_MATCH = 0.05


@final
class OwnMenus:
    """Build the display's own menus from the state and commands it is given.

    Reads the window's settings and tells them what the user chose; it does not own
    that state.
    """

    _settings: WindowPreferences
    _fonts: FontsMenu
    _windows: WindowsMenu
    _help: HelpMenu
    _chrome: WindowChromeCommands
    _is_tiling: Callable[[], bool]
    _on_toggle_tiling: Callable[[], None]
    __slots__ = (
        "_chrome",
        "_fonts",
        "_help",
        "_is_tiling",
        "_on_toggle_tiling",
        "_settings",
        "_windows",
    )

    @classmethod
    def for_tiles(
        cls,
        settings: WindowPreferences,
        get_all_frames: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        tiles: TiledFrames,
        help_menu: HelpMenu,
        chrome: WindowChromeCommands,
    ) -> Self:
        """Bind all Frames commands to the Display's current tile manager."""
        return cls(
            settings=settings,
            get_all_frames=get_all_frames,
            addressing=addressing,
            on_tile_all=tiles.tile_all,
            can_tile_all=lambda: tiles.can_tile_all,
            rooms=tiles,
            is_tiling=lambda: tiles.is_tiling,
            on_toggle_tiling=tiles.toggle_tiling,
            on_raise_frame=tiles.raise_frame,
            help_menu=help_menu,
            chrome=chrome,
        )

    def __new__(
        cls,
        *,
        settings: WindowPreferences,
        get_all_frames: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        on_tile_all: Callable[[], None],
        can_tile_all: Callable[[], bool],
        is_tiling: Callable[[], bool],
        on_toggle_tiling: Callable[[], None],
        on_raise_frame: Callable[[str, HubId], None],
        help_menu: HelpMenu,
        chrome: WindowChromeCommands,
        rooms: MenuRooms,
    ) -> Self:
        self = super().__new__(cls)
        self._settings = settings
        self._fonts = FontsMenu(settings.interface_font, settings.terminal_font)
        self._windows = WindowsMenu(
            get_all=get_all_frames,
            addressing=addressing,
            on_tile_all=on_tile_all,
            can_tile=can_tile_all,
            on_raise_frame=on_raise_frame,
            rooms=rooms,
        )
        self._help = help_menu
        self._chrome = chrome
        self._is_tiling = is_tiling
        self._on_toggle_tiling = on_toggle_tiling
        return self

    def lux_section(self) -> Submenu:
        """Return the Lux menu — the display owns the leftmost bar section."""
        return self._lux_menu()

    def chrome_sections(self) -> list[Submenu]:
        """Return Frames and Help — the display owns the two rightmost sections.

        The bar composer places agent-supplied and callback (``Projects``,
        ``Services``) sections between :meth:`lux_section` and
        these, so ``Projects`` reads second-from-left and window-chrome menus
        stay pinned to the right.
        """
        return [self._windows.section(), self._help.section()]

    def _lux_menu(self) -> Submenu:
        """Build the Lux menu: settings, fonts, quit."""
        return Submenu(
            "Lux",
            [
                self._settings_menu(),
                self._fonts.section(),
                MenuSeparator(),
                MenuItem(
                    "Quit",
                    self._chrome.quit,
                    shortcut=Platform.current().quit_shortcut,
                ),
            ],
        )

    def _settings_menu(self) -> Submenu:
        """Build the Settings submenu: theme, window chrome, opacity."""
        decorated = self._settings.decorated
        return Submenu(
            "Settings",
            [
                self._theme_menu(),
                MenuSeparator(),
                MenuItem.toggle(
                    "Tile Frames", self._on_toggle_tiling, checked=self._is_tiling()
                ),
                MenuItem.toggle(
                    "Frame Names",
                    self._settings.toggle_tile_names,
                    checked=self._settings.tile_names_shown,
                ),
                MenuSeparator(),
                MenuItem.toggle(
                    "Always on Top",
                    self._toggle_top_most,
                    checked=self._chrome.top_most(),
                ),
                MenuItem.toggle(
                    "Borderless",
                    lambda: self._settings.set_decorated(decorated=not decorated),
                    checked=not decorated,
                ),
                MenuSeparator(),
                self._opacity_menu(),
            ],
        )

    def _theme_menu(self) -> Submenu:
        """Build the theme picker from the themes the display offers."""
        return Submenu("Theme", [self._theme_item(t) for t in self._settings.themes])

    def _theme_item(self, theme: NamedTheme) -> MenuItem:
        """Build one theme choice; selecting it applies that theme."""
        name = theme.name
        return MenuItem.toggle(
            theme.title,
            lambda: self._settings.apply_theme(name),
            checked=self._settings.current_theme == name,
        )

    def _opacity_menu(self) -> Submenu:
        """Build the opacity presets, checking the one in effect."""
        return Submenu("Opacity", [self._opacity_item(p) for p in _OPACITY_PRESETS])

    def _opacity_item(self, percent: int) -> MenuItem:
        """Build one opacity preset; selecting it applies that opacity."""
        value = percent / 100.0
        in_effect = abs(self._settings.opacity - value) < _OPACITY_MATCH
        return MenuItem.toggle(
            f"{percent}%", lambda: self._settings.set_opacity(value), checked=in_effect
        )

    def _toggle_top_most(self) -> None:
        """Flip whether the window floats above other applications."""
        self._chrome.set_top_most(on=not self._chrome.top_most())
