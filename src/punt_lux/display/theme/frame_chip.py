"""FrameChip -- the hover chip a tile shows in place of a title bar."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

if TYPE_CHECKING:
    from punt_lux.display.frame_presentation import Gesture
    from punt_lux.display.theme.lux_theme import LuxTheme

__all__ = ["FrameChip"]


@final
class FrameChip:
    """A small chip over a tile's top-right corner: title, dock and end buttons.

    It shows only while the pointer is in the tile's top strip, a band the height
    of the chip along the tile's top edge, and the window under the pointer is the
    tile or the chip, so it covers content only when the user reaches for it and
    never over a menu or a floating frame. It is its own small undecorated ImGui
    window above the tile, so what lies under it, a table header or a scroll area,
    gets neither hover nor click. Its title is elided so the chip never grows wider
    than the tile.
    """

    _NAME = "##frame_chip"
    _DOCK = "\u2013##chip_dock"
    _END = "\u00d7##chip_end"
    _ELLIPSIS = "\u2026"
    _PAD_Y = 2.0
    _EDGE = 1.0

    _imgui: Any  # imgui_bundle ships no type stubs
    _theme: LuxTheme
    __slots__ = ("_imgui", "_theme")

    def __new__(cls, imgui: Any, theme: LuxTheme) -> Self:
        """Build a chip that paints ``theme`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        return self

    def paint(self, title: str, *, offers_end: bool) -> Gesture:
        """Show the chip over the current window if the pointer is in its strip.

        Returns ``ended`` or ``minimized`` when a button was pressed.
        """
        imgui = self._imgui
        style = imgui.get_style()
        pad = style.frame_padding.x
        spacing = style.item_spacing.x
        labels = (self._DOCK, self._END) if offers_end else (self._DOCK,)
        buttons = sum(self._button_width(label) for label in labels)
        buttons += spacing * len(labels)
        height = imgui.get_font_size() + 2.0 * (self._PAD_Y + self._EDGE)
        origin = imgui.get_window_pos()
        tile_width = imgui.get_window_width()
        inset = self._theme.border_size
        strip_high = imgui.ImVec2(origin.x + tile_width, origin.y + inset + height)
        if not self._is_wanted(imgui.ImVec2(origin.x, origin.y), strip_high):
            return "none"
        frame = 2.0 * (pad + self._EDGE)
        shown = self._elided(title, tile_width - 2.0 * inset - frame - buttons)
        width = frame + imgui.calc_text_size(shown).x + buttons
        imgui.set_next_window_pos(
            imgui.ImVec2(origin.x + tile_width - width - inset, origin.y + inset)
        )
        imgui.set_next_window_size(imgui.ImVec2(width, height))
        tile_name = str(imgui.internal.get_current_window().name)
        return self._window(shown, labels, pad, tile_name)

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

    def _window(
        self, title: str, labels: tuple[str, ...], pad: float, tile_name: str
    ) -> Gesture:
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
        imgui.push_style_var(imgui.StyleVar_.window_padding.value, (pad, self._PAD_Y))
        # ImGui's default minimum window size would make the chip taller than a line.
        imgui.push_style_var(imgui.StyleVar_.window_min_size.value, (1.0, 1.0))
        imgui.push_style_var(imgui.StyleVar_.window_border_size.value, self._EDGE)
        imgui.push_style_var(imgui.StyleVar_.window_rounding.value, theme.rounding)
        imgui.push_style_color(
            imgui.Col_.border.value, theme.inactive_border.as_tuple()
        )
        imgui.push_style_color(
            imgui.Col_.window_bg.value, theme.chip_background.as_tuple()
        )
        imgui.push_style_color(imgui.Col_.text.value, theme.chip_text.as_tuple())
        imgui.begin(self._NAME, None, mask)
        # A click on the tile raises it over the chip; the chip takes its place back.
        imgui.internal.bring_window_to_display_front(
            imgui.internal.get_current_window()
        )
        imgui.text(title)
        gesture: Gesture = "none"
        for label in labels:
            imgui.same_line()
            if imgui.small_button(label):
                gesture = "ended" if label == self._END else "minimized"
        self._hand_focus_back(tile_name)
        imgui.end()
        imgui.pop_style_color(3)
        imgui.pop_style_var(4)
        return gesture

    def _hand_focus_back(self, tile_name: str) -> None:
        """Give keyboard focus back to the tile when a click ends on the chip.

        ImGui focuses any window a press lands on; the chip is only an overlay,
        so focus returns to the tile that owns it once the button lifts. Call
        inside the chip's window.
        """
        imgui = self._imgui
        if imgui.is_window_hovered() and imgui.is_mouse_released(0):
            imgui.set_window_focus(tile_name)

    def _button_width(self, label: str) -> float:
        imgui = self._imgui
        shown = label.split("##")[0]
        return float(
            imgui.calc_text_size(shown).x + 2.0 * imgui.get_style().frame_padding.x
        )

    def _elided(self, title: str, room: float) -> str:
        """Return ``title``, cut with an ellipsis to fit ``room`` pixels."""
        imgui = self._imgui
        if imgui.calc_text_size(title).x <= room:
            return title
        cut = title
        while cut and imgui.calc_text_size(cut + self._ELLIPSIS).x > room:
            cut = cut[:-1]
        return cut + self._ELLIPSIS
