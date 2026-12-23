"""The menus the display owns: Lux, Windows, and Help.

These are the display's own commands — the theme, the window, the frames, the
version it is running — as against the menus the Hub replicates to it. They are
built here rather than in the manager so that holding replicated state and
offering the display's own commands are two objects with one job each: this one
knows nothing about the Hub, and the manager knows nothing about opacity presets.

The Windows menu is :class:`~punt_lux.display.menus.windows_menu.WindowsMenu`'s,
composed here alongside the other two. Where a window sits has nothing to do
with the theme it is painted in, so the two are not one object. The same goes
for the Help menu, which is :class:`~punt_lux.display.menus.help_menu.HelpMenu`'s.

Every item reads live state at the moment the menu is composed, so a preset shows
as in effect according to how the display is right now rather than how it was
when the manager was built.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.help_menu import HelpMenu
from punt_lux.display.menus.model import Submenu
from punt_lux.display.menus.windows_menu import WindowsMenu

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.menus.window_preferences import (
        NamedTheme,
        WindowPreferences,
    )
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.tiling.tile_action import TileAction
    from punt_lux.display.window_chrome import WindowChromeCommands
    from punt_lux.wire.model.identity import HubId

__all__ = ["OwnMenus"]

_FONT_STEP = 0.1
_FONT_MIN = 0.5
_FONT_MAX = 3.0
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
    _windows: WindowsMenu
    _help: HelpMenu
    _chrome: WindowChromeCommands
    _is_tiling: Callable[[], bool]
    _on_toggle_tiling: Callable[[], None]
    _names_shown: Callable[[], bool]
    _on_toggle_names: Callable[[], None]
    __slots__ = (
        "_chrome",
        "_help",
        "_is_tiling",
        "_names_shown",
        "_on_toggle_names",
        "_on_toggle_tiling",
        "_settings",
        "_windows",
    )

    def __new__(
        cls,
        *,
        settings: WindowPreferences,
        get_frames: Callable[[], Mapping[str, Frame]],
        get_docked: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        on_clear_all: Callable[[], None],
        on_fit_all: Callable[[], None],
        is_tiling: Callable[[], bool],
        on_toggle_tiling: Callable[[], None],
        names_shown: Callable[[], bool],
        on_toggle_names: Callable[[], None],
        on_tile_action: Callable[[TileAction], None],
        on_raise_frame: Callable[[str, HubId], None],
        on_open_performance: Callable[[], None],
        chrome: WindowChromeCommands,
        layout: KeyLayout,
    ) -> Self:
        self = super().__new__(cls)
        self._settings = settings
        self._windows = WindowsMenu(
            get_frames=get_frames,
            get_docked=get_docked,
            addressing=addressing,
            on_clear_all=on_clear_all,
            on_fit_all=on_fit_all,
            is_tiling=is_tiling,
            on_tile_action=on_tile_action,
            on_raise_frame=on_raise_frame,
            chrome=chrome,
            layout=layout,
        )
        self._help = HelpMenu(on_open_performance)
        self._chrome = chrome
        self._is_tiling = is_tiling
        self._on_toggle_tiling = on_toggle_tiling
        self._names_shown = names_shown
        self._on_toggle_names = on_toggle_names
        return self

    def lux_section(self) -> Submenu:
        """Return the Lux menu — the display owns the leftmost bar section."""
        return self._lux_menu()

    def chrome_sections(self) -> list[Submenu]:
        """Return Windows and Help — the display owns the two rightmost sections.

        The bar composer places agent-supplied and callback (``Projects``,
        ``Services``) sections between :meth:`lux_section` and
        these, so ``Projects`` reads second-from-left and window-chrome menus
        stay pinned to the right.
        """
        return [self._windows.section(), self._help.section()]

    def _lux_menu(self) -> Submenu:
        """Build the Lux menu: settings, font size, quit."""
        return Submenu(
            "Lux",
            [
                self._settings_menu(),
                MenuSeparator(),
                MenuItem("Increase Font", lambda: self._step_font(_FONT_STEP)),
                MenuItem("Decrease Font", lambda: self._step_font(-_FONT_STEP)),
                MenuSeparator(),
                MenuItem("Quit", self._chrome.quit, shortcut="Cmd+Q"),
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
                    "Frame Names", self._on_toggle_names, checked=self._names_shown()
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
        return MenuItem(
            name.replace("_", " ").title(), lambda: self._settings.apply_theme(name)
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

    def _step_font(self, delta: float) -> None:
        """Step the font scale by *delta*, held inside the supported range."""
        scale = round(self._settings.font_scale + delta, 1)
        self._settings.set_font_scale(min(max(scale, _FONT_MIN), _FONT_MAX))

    def _toggle_top_most(self) -> None:
        """Flip whether the window floats above other applications."""
        self._chrome.set_top_most(on=not self._chrome.top_most())
