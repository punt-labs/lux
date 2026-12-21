"""Native window, font and addon setup, separate from render-loop lifecycle."""

from __future__ import annotations

import logging
from importlib import import_module
from typing import TYPE_CHECKING, Any, Self

from punt_lux.display.fonts import FontLoader
from punt_lux.display.idle_screen import render_idle
from punt_lux.display.macos import set_regular_activation_policy
from punt_lux.display.markdown_font import MarkdownFont
from punt_lux.display.markdown_headers import MarkdownHeaders
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.opaque_surfaces import OpaqueSurfaces
from punt_lux.display.window_geometry_keeper import WindowGeometryKeeper

if TYPE_CHECKING:
    from punt_lux.display.display_log import ErrorRecorder

logger = logging.getLogger(__name__)


class DisplaySetup:
    """Build native startup options; the coordinator only supplies callbacks.

    Owns the markdown options, so it also owns where a clicked link goes.
    """

    _links: MarkdownLinks

    def __new__(cls, record_error: ErrorRecorder) -> Self:
        self = super().__new__(cls)
        self._links = MarkdownLinks.over_desktop(record_error)
        return self

    @classmethod
    def routing(cls, links: MarkdownLinks) -> Self:
        """Return a setup that sends clicked markdown links to ``links``."""
        self = super().__new__(cls)
        self._links = links
        return self

    @property
    def markdown_links(self) -> MarkdownLinks:
        """Return the router for links clicked in rendered markdown."""
        return self._links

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
            rich_md = import_module("imgui_bundle.rich_md")

            options = rich_md.MarkdownOptions()
            options.font_options.regular_size = FontLoader.BODY_SIZE
            options.font_options.code_block_size_factor = 0.85
            MarkdownFont().apply_to(options, hello_imgui.add_assets_search_path)
            MarkdownHeaders().apply_to(options)
            self._links.install(options)
            addons.with_markdown_options = options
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
