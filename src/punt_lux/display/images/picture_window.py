"""PictureWindow -- the size a floating window holding only a picture opens at."""

from __future__ import annotations

from typing import Any, ClassVar, Self, final  # Any: ImGui has no type stubs

from punt_lux.display.images.extent import Extent
from punt_lux.display.images.picture_viewer import PictureViewer
from punt_lux.display.theme.float_border import FloatBorder

__all__ = ["PictureWindow"]


@final
class PictureWindow:
    """Size a window to a picture's shape, never larger than the screen."""

    # The share of the screen a window opens at, at most.
    _FILL: ClassVar[float] = 0.75
    # The least room on each side, in text lines, so a small picture can zoom.
    _LEAST_EMS: ClassVar[float] = 12.0

    _picture: Extent
    _has_tabs: bool
    __slots__ = ("_has_tabs", "_picture")

    def __new__(cls, picture: Extent, *, has_tabs: bool = False) -> Self:
        self = super().__new__(cls)
        self._picture = picture
        self._has_tabs = has_tabs
        return self

    def size(self, imgui: Any) -> tuple[float, float]:
        """Return the window size, title bar and buttons included.

        No narrower than the buttons; the title's own floor is the caller's.
        """
        bar = PictureViewer.toolbar()
        pad = FloatBorder.content_pad()
        pad_x, pad_y = 2 * pad[0], 2 * pad[1]
        chrome = FloatBorder.title_band() + bar.height + pad_y
        if self._has_tabs:
            chrome += imgui.get_frame_height() + imgui.get_style().item_spacing.y
        screen = imgui.get_main_viewport().work_size
        limit = Extent(screen.x * self._FILL - pad_x, screen.y * self._FILL - chrome)
        shown = self._picture.scaled(self._picture.fit_scale(limit))
        least = self._LEAST_EMS * imgui.get_font_size()
        width = max(shown.width, bar.width, least)
        return (width + pad_x, max(shown.height, least) + chrome)
