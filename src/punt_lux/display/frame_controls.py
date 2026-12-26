"""FrameControls -- the buttons a frame shows for itself, tiled or floating."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.frame_chip import FrameChip
from punt_lux.display.theme.title_bar_dash import TitleBarDash
from punt_lux.display.title_bar_slots import TitleBarSlots

if TYPE_CHECKING:
    from punt_lux.display.frame_presentation import Gesture
    from punt_lux.display.replica import Frame
    from punt_lux.display.theme.lux_theme import LuxTheme

__all__ = ["FrameControls"]


@final
class FrameControls:
    """A tile's hover chip, or a floating frame's title bar dash and double-click."""

    _FIRST_CLICK = "##title_first_click"

    _imgui: Any  # imgui_bundle ships no type stubs
    _theme: LuxTheme
    __slots__ = ("_imgui", "_theme")

    def __new__(cls, imgui: Any, theme: LuxTheme) -> Self:
        """Build the controls that paint ``theme`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        return self

    def paint(self, frame: Frame, *, is_tile: bool) -> Gesture:
        """Paint ``frame``'s buttons in its window; return the gesture one made.

        Call inside the frame's window, after its content. A tile shows its chip
        while the pointer is in its strip; a float always shows its dash, and a
        double-click on the rest of its title bar docks it too.
        """
        if is_tile:
            chip = FrameChip(self._imgui, self._theme)
            return chip.paint(offers_end=frame.end_button.offered)
        slots = TitleBarSlots.of(frame)
        pressed = TitleBarDash(self._imgui).paint(slots)
        return "minimized" if pressed or self._title_double_clicked(slots) else "none"

    def _title_double_clicked(self, slots: TitleBarSlots) -> bool:
        """Whether this title bar, clear of its buttons, was just double-clicked."""
        imgui = self._imgui
        left = imgui.MouseButton_.left
        if not imgui.is_mouse_clicked(left) or not self._on_title(slots):
            return False
        # ImGui counts clicks by place and time alone, so a first click that docked
        # or closed the frame above would pair with one here. The window's own
        # storage holds when its title last took a first click.
        storage = imgui.get_state_storage()
        key = imgui.get_id(self._FIRST_CLICK)
        if not imgui.is_mouse_double_clicked(left):
            storage.set_float(key, imgui.get_time())
            return False
        since = imgui.get_time() - storage.get_float(key, float("-inf"))
        return bool(since <= imgui.get_io().mouse_double_click_time)

    def _on_title(self, slots: TitleBarSlots) -> bool:
        """Whether the pointer is on this window's title bar, clear of its buttons."""
        imgui = self._imgui
        if not slots.has_dock or imgui.is_window_docked():
            return False
        # A covering window or popup takes the hover, so its clicks are not ours.
        if not imgui.is_window_hovered():
            return False
        origin, size = imgui.get_window_pos(), imgui.get_window_size()
        band = FloatBorder.title_band()
        title_end = (origin.x + size.x - slots.reserved_width(band), origin.y + band)
        return bool(
            imgui.is_mouse_hovering_rect((origin.x, origin.y), title_end, clip=False)
        )
