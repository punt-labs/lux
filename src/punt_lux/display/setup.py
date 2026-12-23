"""Native window, font and addon setup, separate from render-loop lifecycle."""

from __future__ import annotations

import logging
from importlib import import_module
from typing import TYPE_CHECKING, Any, Self

from punt_lux.display.fonts import FontLoader
from punt_lux.display.idle_screen import render_idle
from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_dispatch import KeyDispatch
from punt_lux.display.keys.keymap_file import KeymapFile
from punt_lux.display.macos import set_regular_activation_policy
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.opaque_surfaces import OpaqueSurfaces
from punt_lux.display.window_geometry_keeper import WindowGeometryKeeper
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownSizes,
)

if TYPE_CHECKING:
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.keys.key_dispatch import TileSink
    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.keys.shortcut_index import HubMenus

logger = logging.getLogger(__name__)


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
    def keys(layout: KeyLayout, tiles: TileSink, menus: HubMenus) -> KeyDispatch:
        """Return the Display's key dispatch, binding chords to tiles and Hub menus."""
        return KeyDispatch.standard(keys=layout.keymap(), tiles=tiles, menus=menus)

    @staticmethod
    def parameters() -> Any:
        hello_imgui = import_module("imgui_bundle.hello_imgui")

        params = hello_imgui.RunnerParams()
        params.app_window_params.window_title = "Lux"
        WindowGeometryKeeper.at_home().configure(params)
        options = params.imgui_window_params
        options.show_menu_bar = True
        options.show_menu_app = False
        options.show_menu_view = False
        options.show_menu_view_themes = False
        options.show_status_bar = False
        options.show_status_fps = False
        options.remember_status_bar_settings = False
        params.callbacks.load_additional_fonts = FontLoader().load
        params.fps_idling.fps_idle = 30.0
        return params

    def addons(self) -> Any:
        hello_imgui = import_module("imgui_bundle.hello_imgui")
        immapp = import_module("imgui_bundle.immapp")

        addons = immapp.AddOnsParams()
        addons.with_implot = True
        try:
            import_module("imgui_bundle.rich_md")

            addons.with_markdown_options = self._host.options(
                MarkdownDialect(), MarkdownSizes(), hello_imgui.add_assets_search_path
            )
            self._host.install_downloader()
        except ImportError:
            logger.warning("rich_md unavailable; markdown renders as plain text")
            addons.with_markdown = True
        return addons

    @staticmethod
    def post_init() -> None:
        imgui = import_module("imgui_bundle.imgui")

        imgui.get_io().config_flags |= imgui.ConfigFlags_.docking_enable.value
        set_regular_activation_policy()

    @staticmethod
    def background(imgui: Any) -> None:
        """Native docking host and ambient background for the current frame.

        Frame surfaces are made opaque each frame, so it holds after any theme
        change.
        """
        OpaqueSurfaces.apply(imgui)
        imgui.dock_space_over_viewport(
            flags=imgui.DockNodeFlags_.passthru_central_node.value,
        )
        render_idle(imgui)
