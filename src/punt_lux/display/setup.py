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
        params.app_window_params.window_geometry.size = (1200, 800)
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
            imgui_md = import_module("imgui_bundle.imgui_md")

            options = imgui_md.MarkdownOptions()
            options.font_options.regular_size = 13.0
            MarkdownFont().apply_to(options, hello_imgui.add_assets_search_path)
            MarkdownHeaders().apply_to(options)
            self._links.install(options)
            addons.with_markdown_options = options
        except ImportError:
            logger.warning("imgui_md unavailable; markdown renders as plain text")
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

        Also makes frame windows opaque: ImGui's themes leave ``window_bg`` a
        little translucent, so a frame stacked over another lets it show through.
        A frame that sets ``no_background`` stays transparent by its window flag.
        Set each frame so it holds after any theme change.
        """
        window_bg = imgui.get_style().color_(imgui.Col_.window_bg)
        window_bg.w = 1.0
        imgui.dock_space_over_viewport(
            flags=imgui.DockNodeFlags_.passthru_central_node.value,
        )
        render_idle(imgui)
