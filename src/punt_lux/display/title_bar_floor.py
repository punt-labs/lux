"""TitleBarFloor — how a floating frame's title and buttons share its width."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.fonts import FontLoader
from punt_lux.display.theme.elided_name import ElidedName
from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.look_dot import LookDot
from punt_lux.display.theme.scale import Scale
from punt_lux.display.title_bar_slots import TitleBarSlots

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame

__all__ = ["TitleBarFloor"]


@final
class TitleBarFloor:
    """Keep a title clear of the buttons at the right of its title bar.

    ImGui sets the title between the window's edge and the close button, aligned
    by ``window_title_align``, and knows nothing of the info disc and dash left
    of that button. A frame sized to short content is made wide enough for its
    title, and a title that still does not fit is cut from the front, short of the
    buttons.
    """

    # Right-aligned text always reaches the disc, so the alignment is capped
    # short of 1, where the width needed would grow without bound.
    _MAX_TITLE_ALIGN: ClassVar[float] = 0.9
    _DOT_GAP: ClassVar[float] = 6.0  # from the dot to the name after it

    _imgui: Any  # ImGui has no type stubs
    __slots__ = ("_imgui",)

    def __new__(cls, imgui: Any) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        return self

    def minimum_width(self, frame: Frame, title: str, cap: float) -> float:
        """Return the narrowest width that shows ``title`` whole, at most ``cap``.

        A title wider than ``cap`` is cut short of the buttons, so the frame is
        not grown past ``cap``. A frame with no title bar needs none.

        Args:
            frame: The frame whose title bar is measured.
            title: The window label ImGui draws; text after ``##`` is hidden.
            cap: The widest the frame may open.
        """
        if frame.hints.flags.get("no_title_bar", False):
            return 0.0
        # Room for the dot is kept from the start, so a later dot cuts no name.
        named = self._dot_room() + title.partition("##")[0]
        with FontLoader.header_face():
            text = ElidedName.whole_width(self._imgui, named)
        left, right, reserved = self._bounds(frame)
        # The title's text ends at ``left + align * (width - left - right - text)
        # + text``; solve for the width that puts that end before the buttons.
        align = self._align()
        needed: float = left + text + (reserved - align * right) / (1.0 - align)
        # ImGui truncates a constrained size to whole pixels, so round up.
        return min(float(math.ceil(needed)), cap)

    def fitted_label(self, frame: Frame, label: str, *, dotted: bool = False) -> str:
        """Return ``label`` with its title cut to end before the buttons.

        The title is cut as a tile's name is: the host and owner give way first.
        The window is measured as it was last painted, so a label whose window
        does not exist yet is returned whole, as is one with no ``###`` ID. A
        ``dotted`` title starts further right, which leaves the dot its place.
        """
        lead = ""
        if dotted and not frame.hints.flags.get("no_title_bar", False):
            lead = self._dot_room()
        title, mark, identity = label.partition("###")
        if not mark:
            return lead + label
        imgui = self._imgui
        window = imgui.internal.find_window_by_name(label)
        if window is None:
            return lead + label
        left, right, reserved = self._bounds(frame)
        align = self._align()
        width = window.size_full.x
        room = width - reserved - left - align * (width - left - right)
        with FontLoader.header_face():
            room -= imgui.calc_text_size(lead).x if lead else 0.0
            name = ElidedName(imgui, title, room / (1.0 - align))
        return f"{lead}{name.lead}{name.last}{mark}{identity}"

    def _dot_room(self) -> str:
        """Return the blanks that make room for the dot before a title."""
        with FontLoader.header_face():
            blank = float(self._imgui.calc_text_size(" ").x)
        room = 2.0 * LookDot.radius() + Scale.px(self._DOT_GAP)
        return " " * math.ceil(room / blank)

    def _align(self) -> float:
        align = self._imgui.get_style().window_title_align.x
        return float(min(align, self._MAX_TITLE_ALIGN))

    def _bounds(self, frame: Frame) -> tuple[float, float, float]:
        """Return ImGui's title margins, left and right, and the buttons' room."""
        imgui = self._imgui
        spacing = imgui.get_style().item_inner_spacing.x
        pad = FloatBorder.title_pad()
        right = pad
        if frame.end_button.offered:
            right += imgui.get_font_size() + spacing
        slots = TitleBarSlots.of(frame)
        # The margin keeps the last letter visibly apart from the buttons.
        reserved = slots.reserved_width(FloatBorder.title_band()) + 2.0 * spacing
        return pad, right, reserved
