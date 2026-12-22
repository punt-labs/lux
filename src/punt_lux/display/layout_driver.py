"""LayoutDriver -- reads the pointer and popups from ImGui for the tile layout."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.tiling.placement import Mode
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame
    from punt_lux.display.tiling.tile_layout import TileLayout

__all__ = ["LayoutDriver"]


@final
class LayoutDriver:
    """Read the pointer and popups from ImGui to steer the layout's selection."""

    _layout: TileLayout
    __slots__ = ("_layout",)

    def __new__(cls, layout: TileLayout) -> Self:
        """Build a driver for ``layout``."""
        self = super().__new__(cls)
        self._layout = layout
        return self

    def focus_for(
        self, imgui: Any
    ) -> HubScopedKey | None:  # PY-TS-14 OK: absence is no focus to assert
        """Return the frame whose window must take ImGui focus this pass, if any.

        A newly selected frame takes it once when that does something, and waits
        while a popup is open. While a frame that cannot read keys is selected, the
        input owner holds it so typed keys still reach it. The owner's claim waits
        while a button is down, so it never steals the click in progress.
        """
        if self._popup_open(imgui):
            return None
        requested = self._layout.take_focus_request()
        owner = self._layout.input_owner
        if requested is not None and self._wants_window_focus(requested):
            return requested
        if not self._layout.is_tiling or owner == self._layout.selected:
            return None
        if imgui.is_mouse_down(0):
            return None
        return owner

    def select_under_pointer(self, frame: Frame, imgui: Any) -> None:
        """Select the hovered frame on a click, or when the pointer moved onto it."""
        key = HubScopedKey(frame.hub, frame.frame_id)
        if imgui.is_mouse_clicked(0):
            self._layout.select(key)
            return
        delta = imgui.get_io().mouse_delta
        self._layout.pointer_over(
            key,
            moved=bool(delta.x or delta.y),
            button_held=imgui.is_mouse_down(0),
            popup_open=self._popup_open(imgui),
        )

    def _wants_window_focus(self, frame: HubScopedKey) -> bool:
        """Return whether ImGui focus does anything for ``frame``.

        Tiles never overlap, so focus matters in a tile only as the keyboard's
        target; a floating, full-screen or untiled frame also needs it to come
        to the front.
        """
        if self._layout.placement(frame).mode is not Mode.TILED:
            return True
        return frame == self._layout.input_owner

    @staticmethod
    def _popup_open(imgui: Any) -> bool:
        return bool(imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id.value))
