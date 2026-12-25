"""ModalWindow -- a modal popup framed as a selected floating frame."""

from __future__ import annotations

from typing import Any, Self, final

from punt_lux.display.renderers.imgui.title_bar_width import TitleBarWidth
from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.worn_palette import WornPalette

__all__ = ["ModalWindow"]


@final
class ModalWindow:
    """Begin the popup of a dialog or a modal through ``imgui``."""

    _imgui: Any  # imgui_bundle ships no type stubs
    __slots__ = ("_imgui",)

    def __new__(cls, imgui: Any) -> Self:
        """Build the window of popups painted through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        return self

    def begin(self, popup_name: str, *, title: str, least_width: float) -> bool:
        """Begin the popup, never narrower than its title; return if it shows."""
        imgui = self._imgui
        border = FloatBorder.modal(imgui, WornPalette.current())
        with border:
            # Measured here, in the face, padding and border the title bar takes.
            width = max(least_width, TitleBarWidth.measure(title).minimum())
            imgui.set_next_window_size_constraints(
                (width, 0.0), (imgui.FLT_MAX, imgui.FLT_MAX)
            )
            visible, _p_open = imgui.begin_popup_modal(popup_name, True)  # noqa: FBT003
        if visible:
            border.paint_edges(has_title=True, casts_shadow=True)
        return bool(visible)
