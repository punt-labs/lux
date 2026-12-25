"""TitleBarFloor — the narrowest frame width that shows a whole title."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.fonts import FontLoader
from punt_lux.display.menus.frame_info_glyph import FrameInfoGlyph
from punt_lux.display.theme.float_border import FloatBorder

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame

__all__ = ["TitleBarFloor"]


@final
class TitleBarFloor:
    """Measure the width a frame needs so its title ends before the info disc.

    ImGui sets the title in the space between the collapse arrow and the close
    button, aligned by ``window_title_align``; the info disc sits left of the
    close button, inside that space. A frame sized to short content would put
    the title's last letters under the disc, so the frame must be this wide.
    """

    # Right-aligned text always reaches the disc, so the alignment is capped
    # short of 1, where the width needed would grow without bound.
    _MAX_TITLE_ALIGN: ClassVar[float] = 0.9

    _imgui: Any  # ImGui has no type stubs
    __slots__ = ("_imgui",)

    def __new__(cls, imgui: Any) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        return self

    def minimum_width(self, frame: Frame, title: str, cap: float) -> float:
        """Return the narrowest width that shows ``title`` whole, at most ``cap``.

        A title wider than ``cap`` is clipped by ImGui before the disc, so the
        frame is not grown past ``cap``. A frame with no title bar needs none.

        Args:
            frame: The frame whose title bar is measured.
            title: The window label ImGui draws; text after ``##`` is hidden.
            cap: The widest the frame may open.
        """
        if frame.hints.flags.get("no_title_bar", False):
            return 0.0
        imgui = self._imgui
        style = imgui.get_style()
        with FontLoader.header_face():
            text = imgui.calc_text_size(title, hide_text_after_double_hash=True).x
        button = imgui.get_font_size() + style.item_inner_spacing.x
        left = FloatBorder.title_pad() + button
        right = FloatBorder.title_pad() + (button if frame.end_button.offered else 0.0)
        # The margin keeps the last letter visibly apart from the disc.
        margin = FloatBorder.title_pad() + 2.0 * style.item_inner_spacing.x
        reserved = FrameInfoGlyph.reserved_width(FloatBorder.title_band()) + margin
        # The title's text ends at ``left + align * (width - left - right - text)
        # + text``; solve for the width that puts that end before the disc.
        align = min(style.window_title_align.x, self._MAX_TITLE_ALIGN)
        needed: float = left + text + (reserved - align * right) / (1.0 - align)
        # ImGui truncates a constrained size to whole pixels, so round up.
        return min(float(math.ceil(needed)), cap)
