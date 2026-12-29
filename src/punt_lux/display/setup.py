"""Native window, font and addon setup, separate from render-loop lifecycle."""

from __future__ import annotations

import logging
from importlib import import_module
from typing import TYPE_CHECKING, Any, Self

from punt_lux.display.glfw_window import GlfwWindow
from punt_lux.display.idle_screen import render_idle
from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.display_keys import DisplayKeys
from punt_lux.display.keys.key_order import KeyOrder
from punt_lux.display.keys.keymap_file import KeymapFile
from punt_lux.display.macos import set_regular_activation_policy
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.settings import (
    ALWAYS_ON_TOP,
    RememberedChrome,
    SettingsFile,
    SettingsStore,
)
from punt_lux.display.settings.split_positions import SplitPositions
from punt_lux.display.window_geometry_keeper import WindowGeometryKeeper
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownSizes,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.keys.display_keys import DisplayPanel
    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.window_chrome import WindowChromeCommands

logger = logging.getLogger(__name__)

# GLFW holds only a callback's address, so each lives as long as the process.
_KEY_CALLBACKS: list[object] = []


class DisplaySetup:
    """Build native startup options; the coordinator only supplies callbacks.

    Owns the markdown host, so it also owns where a click in markdown goes.
    """

    _host: MarkdownHost

    def __new__(cls, record_error: ErrorRecorder) -> Self:
        self = super().__new__(cls)
        self._host = MarkdownHost.over_desktop(record_error)
        return self

    @classmethod
    def routing(cls, host: MarkdownHost) -> Self:
        """Return a setup that sends clicks in rendered markdown to ``host``."""
        self = super().__new__(cls)
        self._host = host
        return self

    @property
    def markdown_host(self) -> MarkdownHost:
        """Return the markdown services: click routing, image policy, contexts."""
        return self._host

    @staticmethod
    def layout(record_error: ErrorRecorder) -> KeyLayout:
        """Return the Display's chords: the defaults, then the user's keymap file."""
        return KeymapFile.at_home().layout(Platform.current(), record_error)

    @staticmethod
    def keys(
        layout: KeyLayout,
        toggle_names: Callable[[], None],
        performance: DisplayPanel,
    ) -> DisplayKeys:
        """Return the Display's Keys panel and key dispatch over one layout."""
        return DisplayKeys(layout, toggle_names, performance)

    @staticmethod
    def settings_store() -> SettingsStore:
        """Return the settings, holding their defaults until a file is named."""
        return SettingsStore()

    @staticmethod
    def keep_settings(store: SettingsStore, record_error: ErrorRecorder) -> None:
        """Restore the user's settings file into ``store`` and save to it.

        Every choice must have been handed out: a key none of them has is reported.
        """
        store.keep_in(SettingsFile.at_home(), record_error)
        store.report_unknown()

    @staticmethod
    def split_positions(store: SettingsStore) -> SplitPositions:
        """Return the divider positions, kept with the other settings."""
        return SplitPositions(store)

    @staticmethod
    def chrome(live: WindowChromeCommands, store: SettingsStore) -> RememberedChrome:
        """Return the window commands, keeping Always on Top in ``store``."""
        return RememberedChrome(live, store.choice(ALWAYS_ON_TOP))

    @staticmethod
    def parameters() -> Any:
        hello_imgui = import_module("imgui_bundle.hello_imgui")

        params = hello_imgui.RunnerParams()
        params.app_window_params.window_title = "Lux"
        WindowGeometryKeeper.at_home().configure(params)
        options = params.imgui_window_params
        # The menu surfaces draw the bar themselves, at the theme's height.
        options.show_menu_bar = False
        options.show_menu_app = False
        options.show_menu_view = False
        options.show_menu_view_themes = False
        options.show_status_bar = False
        options.show_status_fps = False
        options.tweaked_theme.theme = hello_imgui.ImGuiTheme_.imgui_colors_dark
        options.remember_theme = False
        options.remember_status_bar_settings = False
        params.fps_idling.fps_idle = 30.0
        params.callbacks.setup_imgui_config = DisplaySetup.configure_imgui
        return params

    def addons(self) -> Any:
        immapp = import_module("imgui_bundle.immapp")

        addons = immapp.AddOnsParams()
        addons.with_implot = True
        try:
            import_module("imgui_bundle.rich_md")

            addons.with_markdown_options = self._host.options(
                MarkdownDialect(), MarkdownSizes()
            )
            self._host.install_downloader()
        except ImportError:
            logger.warning("rich_md unavailable; markdown renders as plain text")
            addons.with_markdown = True
        return addons

    @staticmethod
    def configure_imgui() -> None:
        """Take Hello ImGui's own settings, without docking.

        Dropping one frame on another then only moves it. Those settings turn
        docking on, and they are applied after ``post_init``.
        """
        hello_imgui = import_module("imgui_bundle.hello_imgui")
        imgui = import_module("imgui_bundle.imgui")

        hello_imgui.imgui_default_settings.setup_default_imgui_config()
        imgui.get_io().config_flags &= ~imgui.ConfigFlags_.docking_enable.value

    @staticmethod
    def post_init() -> None:
        set_regular_activation_policy()
        DisplaySetup._order_keys()

    @staticmethod
    def _order_keys() -> None:
        """Watch the window's keys ahead of the backend, installed by now."""
        hello_imgui = import_module("imgui_bundle.hello_imgui")
        # The imgui_bundle stub omits get_glfw_window_address.
        runner: Any = hello_imgui
        window = GlfwWindow(runner.get_glfw_window_address())
        _KEY_CALLBACKS.append(window.observe_keys(KeyOrder().observe))

    @staticmethod
    def background(imgui: Any) -> None:
        """Paint the desktop, then the ambient background."""
        viewport = imgui.get_main_viewport()
        desktop = imgui.get_style().color_(imgui.Col_.docking_empty_bg)
        imgui.get_window_draw_list().add_rect_filled(
            viewport.pos,
            (viewport.pos.x + viewport.size.x, viewport.pos.y + viewport.size.y),
            imgui.get_color_u32(desktop),
        )
        render_idle(imgui)
