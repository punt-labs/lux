"""FrameChip -- the hover chip a tile shows in place of a title bar's buttons."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

if TYPE_CHECKING:
    from punt_lux.display.frame_presentation import Gesture
    from punt_lux.display.theme.lux_theme import LuxTheme

from punt_lux.display.theme.scale import Scale

__all__ = ["FrameChip"]


@final
class FrameChip:
    """A small chip over a tile's top-right corner: info, dock and end buttons.

    It shows only while the pointer is in the tile's top strip, a band the height
    of the chip along the tile's top edge, and the window under the pointer is the
    tile or the chip, so it covers content only when the user reaches for it and
    never over a menu or a floating frame. It is its own small undecorated ImGui
    window above the tile, so what lies under it, a table header or a scroll area,
    gets neither hover nor click. It holds no name: the tile's name is set into its
    border (:class:`TileBorder`).
    """

    _NAME = "##frame_chip"
    _INFO = "i##chip_info"
    _DOCK = "\u2013##chip_dock"
    _END = "\u00d7##chip_end"
    _GESTURES: ClassVar[dict[str, Gesture]] = {
        _INFO: "info",
        _DOCK: "minimized",
        _END: "ended",
    }
    _BUTTON: ClassVar[tuple[float, float]] = (26.0, 22.0)
    _EDGE = 1.0  # the hairline at the chip's left and bottom

    _imgui: Any  # imgui_bundle ships no type stubs
    _theme: LuxTheme
    __slots__ = ("_imgui", "_theme")

    def __new__(cls, imgui: Any, theme: LuxTheme) -> Self:
        """Build a chip that paints ``theme`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        return self

    def paint(self, *, offers_end: bool) -> Gesture:
        """Show the chip over the current window if the pointer is in its strip.

        Returns ``info``, ``minimized`` or ``ended`` when a button was pressed.
        """
        imgui = self._imgui
        labels: tuple[str, ...] = (self._INFO, self._DOCK)
        if offers_end:
            labels = (*labels, self._END)
        edge = Scale.px(self._EDGE)
        height = Scale.px(self._BUTTON[1]) + edge
        origin = imgui.get_window_pos()
        tile_width = imgui.get_window_width()
        inset = Scale.px(self._theme.TILE_BORDER)
        strip_high = imgui.ImVec2(origin.x + tile_width, origin.y + inset + height)
        if not self._is_wanted(imgui.ImVec2(origin.x, origin.y), strip_high):
            return "none"
        buttons = Scale.px(self._BUTTON[0]) * len(labels)
        width = min(edge + buttons, tile_width - 2.0 * inset)
        imgui.set_next_window_pos(
            imgui.ImVec2(origin.x + tile_width - width - inset, origin.y + inset)
        )
        imgui.set_next_window_size(imgui.ImVec2(width, height))
        tile_name = str(imgui.internal.get_current_window().name)
        return self._window(labels, tile_name)

    def _is_wanted(self, low: Any, high: Any) -> bool:
        """Return whether the pointer is in the strip ``low``..``high`` on our window.

        The strip test is geometry alone, so a menu, a combo list or a floating
        frame lying over the strip must keep the chip away: the window ImGui
        found under the pointer on the last frame decides.
        """
        imgui = self._imgui
        if not imgui.is_mouse_hovering_rect(low, high):
            return False
        hovered = imgui.get_current_context().hovered_window
        if hovered is None:
            return False
        tile = imgui.internal.get_current_window()
        return bool(
            hovered.name == self._NAME or hovered.root_window == tile.root_window
        )

    def _window(self, labels: tuple[str, ...], tile_name: str) -> Gesture:
        imgui = self._imgui
        theme = self._theme
        flags = imgui.WindowFlags_
        mask = (
            flags.no_decoration.value
            | flags.no_move.value
            | flags.no_saved_settings.value
            | flags.no_focus_on_appearing.value
            | flags.no_nav.value
        )
        imgui.push_style_var(imgui.StyleVar_.window_padding.value, (0.0, 0.0))
        # ImGui's default minimum window size would make the chip taller than a line.
        imgui.push_style_var(imgui.StyleVar_.window_min_size.value, (1.0, 1.0))
        imgui.push_style_var(imgui.StyleVar_.window_border_size.value, 0.0)
        imgui.push_style_var(imgui.StyleVar_.item_spacing.value, (0.0, 0.0))
        imgui.push_style_var(imgui.StyleVar_.frame_padding.value, (0.0, 0.0))
        imgui.push_style_var(imgui.StyleVar_.frame_border_size.value, 0.0)
        hover = theme.palette.hover.as_tuple()
        imgui.push_style_color(imgui.Col_.window_bg.value, hover)
        imgui.push_style_color(imgui.Col_.button.value, hover)
        imgui.push_style_color(
            imgui.Col_.button_hovered.value, theme.palette.hairline.as_tuple()
        )
        imgui.push_style_color(imgui.Col_.text.value, theme.palette.dim.as_tuple())
        imgui.begin(self._NAME, None, mask)
        # A click on the tile raises it over the chip; the chip takes its place back.
        imgui.internal.bring_window_to_display_front(
            imgui.internal.get_current_window()
        )
        edge = Scale.px(self._EDGE)
        gesture = self._buttons(labels, edge)
        self._rule(edge)
        self._hand_focus_back(tile_name)
        imgui.end()
        imgui.pop_style_color(4)
        imgui.pop_style_var(6)
        return gesture

    def _buttons(self, labels: tuple[str, ...], edge: float) -> Gesture:
        """Lay the buttons right of the rule, the hovered one's glyph in full."""
        imgui = self._imgui
        size = imgui.ImVec2(*Scale.pair(*self._BUTTON))
        gesture: Gesture = "none"
        imgui.set_cursor_pos(imgui.ImVec2(edge, 0.0))
        for index, label in enumerate(labels):
            if index:
                imgui.same_line()
            if imgui.button(label, size):
                gesture = self._GESTURES[label]
            if imgui.is_item_hovered():
                self._brighten(label)
        return gesture

    def _brighten(self, label: str) -> None:
        imgui = self._imgui
        shown = label.split("##")[0]
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        text = imgui.calc_text_size(shown)
        at = imgui.ImVec2(
            (low.x + high.x - text.x) / 2.0, (low.y + high.y - text.y) / 2.0
        )
        colour = imgui.get_color_u32(self._theme.palette.text.as_tuple())
        imgui.get_window_draw_list().add_text(at, colour, shown)

    def _rule(self, edge: float) -> None:
        """Draw the 1 px grey line down the chip's left side and along its bottom."""
        imgui = self._imgui
        origin = imgui.get_window_pos()
        right = origin.x + imgui.get_window_width()
        bottom = origin.y + imgui.get_window_height()
        colour = imgui.get_color_u32(self._theme.palette.border.as_tuple())
        draw = imgui.get_window_draw_list()
        corner = imgui.ImVec2(origin.x + edge, bottom)
        draw.add_rect_filled(imgui.ImVec2(origin.x, origin.y), corner, colour)
        draw.add_rect_filled(
            imgui.ImVec2(origin.x, bottom - edge),
            imgui.ImVec2(right, bottom),
            colour,
        )

    def _hand_focus_back(self, tile_name: str) -> None:
        """Give keyboard focus back to the tile when a click ends on the chip.

        ImGui focuses any window a press lands on; the chip is only an overlay,
        so focus returns to the tile that owns it once the button lifts. Call
        inside the chip's window.
        """
        imgui = self._imgui
        if imgui.is_window_hovered() and imgui.is_mouse_released(0):
            imgui.set_window_focus(tile_name)
