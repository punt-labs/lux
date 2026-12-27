# pyright: reportMissingModuleSource=false
"""WindowSettings -- the display's own window preferences, and how each is applied.

Every choice under Lux > Settings and Lux > Fonts belongs to the person at the
display: a menu changes them, a Hub may ask for a theme, and a query reads them
back. Each is a saved choice held here beside the call that makes it true on the
live window, so the render loop neither stores them nor knows how a GLFW
attribute or a theme is applied.
"""

from __future__ import annotations

import dataclasses
import functools
import logging
from importlib import import_module
from typing import TYPE_CHECKING, Self, cast, final

from imgui_bundle import hello_imgui

from punt_lux.display.glfw_window import GlfwWindow
from punt_lux.display.settings import (
    BORDERLESS,
    FRAME_NAMES,
    OPACITY,
    THEME,
    TILE_FRAMES,
    Choice,
    SettingsStore,
)
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.display.window_fonts import WindowFonts
from punt_lux.wire.model.messages.menu import UnknownThemeError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.interface_font import InterfaceFont
    from punt_lux.display.menus.window_preferences import NamedTheme
    from punt_lux.display.terminal.terminal_text import TerminalText
    from punt_lux.display.theme.scale import ScaledStyle

logger = logging.getLogger(__name__)

__all__ = ["WindowSettings"]


@dataclasses.dataclass(frozen=True, slots=True)
class _Preferences:
    """One saved choice per setting."""

    borderless: Choice[bool]
    opacity: Choice[float]
    theme: Choice[str]
    tile_frames: Choice[bool]
    frame_names: Choice[bool]

    @classmethod
    def from_store(cls, store: SettingsStore) -> Self:
        """Take each setting's choice from ``store``."""
        return cls(
            borderless=store.choice(BORDERLESS),
            opacity=store.choice(OPACITY),
            theme=store.choice(THEME),
            tile_frames=store.choice(TILE_FRAMES),
            frame_names=store.choice(FRAME_NAMES),
        )


@final
class WindowSettings:
    """The person's choices about the window, and how the window takes them."""

    _prefs: _Preferences
    _fonts: WindowFonts
    _on_theme: Callable[[LuxTheme], None]
    _is_styled: bool  # a theme has been written into ImGui's style
    __slots__ = ("_fonts", "_is_styled", "_on_theme", "_prefs")

    def __new__(
        cls,
        on_theme: Callable[[LuxTheme], None] = lambda _theme: None,
        store: SettingsStore | None = None,  # PY-TS-14 OK: None keeps nothing
    ) -> Self:
        """Take what ``store`` kept; ``on_theme`` hears of each theme worn."""
        self = super().__new__(cls)
        self._on_theme = on_theme
        self._is_styled = False
        store = SettingsStore() if store is None else store
        self._prefs = _Preferences.from_store(store)
        self._fonts = WindowFonts(store)
        return self

    @property
    def themes(self) -> list[NamedTheme]:
        """The themes the window offers."""
        return list(LuxTheme.offered())

    @property
    def decorated(self) -> bool:
        """Whether the window has its title bar."""
        return not self._prefs.borderless.value

    @property
    def opacity(self) -> float:
        """The window's opacity, 0.0 transparent to 1.0 opaque."""
        return self._prefs.opacity.value

    @property
    def interface_font(self) -> InterfaceFont:
        """The face and size the interface is drawn in."""
        return self._fonts.interface

    @property
    def terminal_font(self) -> TerminalText:
        """The face and size terminals are drawn in."""
        return self._fonts.terminal

    @property
    def fonts(self) -> WindowFonts:
        """Every font the person can choose, which the window loads."""
        return self._fonts

    @property
    def current_theme(self) -> str:
        """The snake_case name of the theme in force."""
        return self._prefs.theme.value

    @property
    def theme(self) -> LuxTheme:
        """The theme in force, which owns every colour it changes."""
        return self._look(self._prefs.theme.value)

    @property
    def tile_names_shown(self) -> bool:
        """Whether each tile shows its name in its top border."""
        return self._prefs.frame_names.value

    @property
    def tiling(self) -> Choice[bool]:
        """The Tile Frames switch, which the tile layout reads and changes."""
        return self._prefs.tile_frames

    def window_report(self, **_kwargs: object) -> dict[str, object]:
        """Report opacity, decoration, idle rate, and the size of interface text.

        ``font_scale`` is that size as a multiple of the default size.
        """
        return {
            "opacity": self._prefs.opacity.value,
            "font_scale": self._fonts.interface.scale,
            "decorated": not self._prefs.borderless.value,
            "fps_idle": hello_imgui.get_runner_params().fps_idling.fps_idle,
        }

    def theme_report(self, **_kwargs: object) -> dict[str, object]:
        """Report the current theme and the switchable themes as bare names."""
        return {
            "current": self._prefs.theme.value,
            "available": [t.name for t in LuxTheme.offered()],
        }

    def start(self) -> None:
        """Once the window exists: give it the chosen look and keep its focus still.

        GLFW and HelloImGui cannot suppress the one focus grab macOS gives a
        freshly-created process's first show (a documented limit, not a defect this
        call is meant to close); this stops every grab on a respawned display's later
        reshows.
        """
        window = self._glfw_window()
        window.set_focus_on_show(focus=False)
        if self._prefs.borderless.value:
            window.set_decorated(decorated=False)
        if (opacity := self._prefs.opacity.value) != OPACITY.default:
            window.set_opacity(opacity=opacity)
        self._wear(self._look(self._prefs.theme.value))

    def restyle(self) -> None:
        """Write the theme in force into ImGui's style again.

        HelloImGui styles the window from its own theme while it sets up, so the
        theme is written once that is done.
        """
        self._wear(self._look(self._prefs.theme.value))

    def hold_sizes(self, style: ScaledStyle) -> None:
        """Take the scale of ``style``, then write the theme's sizes at it.

        HelloImGui scales the whole style once more after it reads the desktop's
        scale, which would leave every size scaled twice.
        """
        Scale.follow(style, self._fonts.interface.scale)
        if self._is_styled:
            ImGuiStyleWriter(import_module("imgui_bundle.imgui")).resize()

    def set_decorated(self, *, decorated: bool) -> None:
        """Toggle the window's title bar."""
        self._prefs.borderless.choose(not decorated)
        self._glfw_window().set_decorated(decorated=decorated)

    def set_opacity(self, opacity: float) -> None:
        """Change the window's opacity."""
        self._prefs.opacity.choose(opacity)
        self._glfw_window().set_opacity(opacity=opacity)

    def toggle_tile_names(self) -> None:
        """Show the tiles' names if they are hidden, else hide them."""
        self._prefs.frame_names.choose(not self._prefs.frame_names.value)

    def apply_theme(self, theme_name: str) -> None:
        """Wear and keep the theme called ``theme_name``; refuse and log others."""
        try:
            theme = LuxTheme.named(theme_name)
        except UnknownThemeError as error:
            logger.warning("%s", error)
            return
        self._prefs.theme.choose(theme.name)
        self._wear(theme)

    def _wear(self, theme: LuxTheme) -> None:
        ImGuiStyleWriter(import_module("imgui_bundle.imgui")).write(theme)
        self._is_styled = True
        self._on_theme(theme)

    @staticmethod
    @functools.cache
    def _look(name: str) -> LuxTheme:
        return LuxTheme.named(name)

    @staticmethod
    def _glfw_window() -> GlfwWindow:
        """Return a control handle to the process's live GLFW window."""
        # The imgui_bundle stub omits get_glfw_window_address, so the call is untyped.
        address = cast(
            "int",
            hello_imgui.get_glfw_window_address(),  # type: ignore[attr-defined]
        )
        return GlfwWindow(address)
