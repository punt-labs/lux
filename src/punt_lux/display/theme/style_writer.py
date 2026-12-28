"""ImGuiStyleWriter -- write a theme into ImGui's style, every colour and size."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    from punt_lux.display.theme.lux_theme import LuxTheme
    from punt_lux.display.theme.palette import Rgba

__all__ = ["ImGuiStyleWriter"]


@final
class ImGuiStyleWriter:
    """Set ImGui's whole style from one theme, so nothing is left from another.

    Widgets that take no theme of their own (the bars, the dock chips, the
    renderers) read their colours from the style written here.
    """

    # Which palette role paints each ImGui colour.
    _ROLES: ClassVar[dict[str, str]] = {
        "text": "text",
        "text_disabled": "dim",
        "window_bg": "floating",
        "popup_bg": "floating",
        "nav_windowing_dim_bg": "veil",
        "modal_window_dim_bg": "veil",
        "border": "control",
        "frame_bg": "hover",
        "frame_bg_hovered": "title",
        "frame_bg_active": "border",
        "title_bg": "title",
        "title_bg_active": "title",
        "title_bg_collapsed": "title",
        "menu_bar_bg": "bar",
        "check_mark": "on_ink",
        "checkbox_selected_bg": "ink",
        "slider_grab": "control",
        "slider_grab_active": "control",
        "button": "hover",
        "button_hovered": "border",
        "button_active": "border",
        "header": "hover",
        "header_hovered": "hover",
        "header_active": "border",
        "separator": "hairline",
        "separator_hovered": "dim",
        "separator_active": "ink",
        "scrollbar_grab": "border",
        "scrollbar_grab_hovered": "dim",
        "scrollbar_grab_active": "dim",
        "resize_grip": "border",
        "resize_grip_hovered": "dim",
        "resize_grip_active": "ink",
        "input_text_cursor": "text",
        "tab": "frame",
        "tab_hovered": "title",
        "tab_selected": "hover",
        "tab_selected_overline": "ink",
        "tab_dimmed": "frame",
        "tab_dimmed_selected": "hover",
        "tab_dimmed_selected_overline": "border",
        "docking_preview": "border",
        "docking_empty_bg": "desktop",
        "plot_lines": "text",
        "plot_lines_hovered": "link",
        "plot_histogram": "ink",
        "plot_histogram_hovered": "dim",
        "table_header_bg": "header",
        "table_border_strong": "border",
        "table_border_light": "hairline",
        "table_row_bg_alt": "alt_row",
        "text_link": "link",
        "tree_lines": "hairline",
        "drag_drop_target": "ink",
        "unsaved_marker": "warning",
        "nav_cursor": "ink",
        "nav_windowing_highlight": "ink",
    }
    # Colours drawn over something else: the role, and how much of it shows.
    _VEILS: ClassVar[dict[str, tuple[str, float]]] = {
        "text_selected_bg": ("link", 0.35),
        "drag_drop_target_bg": ("ink", 0.12),
    }
    # Nothing is painted: what lies below shows.
    _CLEAR: ClassVar[tuple[str, ...]] = (
        "child_bg",
        "border_shadow",
        "scrollbar_bg",
        "table_row_bg",
    )
    _SIZES: ClassVar[dict[str, float]] = {
        "window_border_size": 1.0,
        "child_border_size": 1.0,
        "popup_border_size": 1.0,
        "frame_border_size": 1.0,
        "tab_border_size": 1.0,
        "indent_spacing": 25.0,
        "scrollbar_size": 14.0,
        "scrollbar_padding": 3.0,  # keeps the thumb clear of the border
        "grab_min_size": 10.0,
        "window_rounding": 0.0,
        "child_rounding": 0.0,
        "popup_rounding": 0.0,
        "frame_rounding": 0.0,
        "grab_rounding": 0.0,
        "tab_rounding": 0.0,
        "scrollbar_rounding": 0.0,
    }
    _PAIRS: ClassVar[dict[str, tuple[float, float]]] = {
        "window_padding": (8.0, 8.0),
        "frame_padding": (5.0, 2.0),
        "item_spacing": (6.0, 6.0),
        "item_inner_spacing": (6.0, 6.0),
        "cell_padding": (6.0, 6.0),
        # How much of a frame dragged over an edge stays in the window. Down, it
        # is the bottom bar and a title bar, so the title bar is never covered.
        "display_window_padding": (19.0, 56.0),
    }

    _imgui: Any  # imgui_bundle ships no type stubs
    __slots__ = ("_imgui",)

    def __new__(cls, imgui: Any) -> Self:
        """Build a writer of the live style of ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        return self

    def write(self, theme: LuxTheme) -> None:
        """Make ``theme`` the style of everything drawn from the next frame."""
        WornPalette.wear(theme.palette)
        style = self._imgui.get_style()
        for name, role in self._ROLES.items():
            self._paint(style, name, getattr(theme.palette, role))
        for name, (role, alpha) in self._VEILS.items():
            self._paint(style, name, getattr(theme.palette, role).faded(alpha))
        for name in self._CLEAR:
            self._paint(style, name, theme.palette.frame.faded(0.0))
        self.resize()

    def resize(self) -> None:
        """Write the listed style sizes at the worn scale."""
        style = self._imgui.get_style()
        for name, size in self._SIZES.items():
            setattr(style, name, Scale.px(size))
        for name, pair in self._PAIRS.items():
            setattr(style, name, self._imgui.ImVec2(*Scale.pair(*pair)))

    def _paint(self, style: Any, name: str, colour: Rgba) -> None:
        index = getattr(self._imgui.Col_, name).value
        style.set_color_(index, self._imgui.ImVec4(*colour.as_tuple()))
