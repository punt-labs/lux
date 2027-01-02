# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportMissingModuleSource=false
"""Represent the bounds, hover state, and restore target of a docked frame pill.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs. It is handed in
rather than imported so the pill paints into the caller's frame.

The pill is hit-tested against the mouse position rather than through an
``invisible_button``; the dock bar decides whether a click reaches it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from imgui_bundle import ImVec2

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame, SceneReplica

from punt_lux.display.theme.look_dot import LookDot
from punt_lux.display.theme.scale import Scale

__all__ = ["DockPill"]

_TEXT_PAD = 8.0
_DOT_GAP = 5.0  # between the dot and the title


@final
class DockPill:
    """A docked frame drawn as a bordered chip, sized to its own title."""

    _imgui: Any  # the caller's imgui module; imgui_bundle ships no type stubs
    _frame: Frame
    _title: str
    _low: ImVec2
    _high: ImVec2
    _is_marked: bool  # a dot leads the title
    __slots__ = ("_frame", "_high", "_imgui", "_is_marked", "_low", "_title")

    def __new__(
        cls, imgui: Any, frame: Frame, title: str, low: ImVec2, high: ImVec2
    ) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._frame = frame
        self._title = title
        self._low = low
        self._high = high
        self._is_marked = False
        return self

    @classmethod
    def at(
        cls, imgui: Any, frame: Frame, title: str, anchor: ImVec2, height: float
    ) -> Self:
        """Build a pill with the frame title at the given top-left anchor.

        Its width is its title's, so the bar cannot know where the next pill
        starts without building this one first — which is why overflow is
        decided against :attr:`right` rather than computed ahead of the layout.
        """
        width = imgui.calc_text_size(title).x + Scale.px(_TEXT_PAD) * 2.0
        return cls(
            imgui, frame, title, anchor, ImVec2(anchor.x + width, anchor.y + height)
        )

    def marked(self) -> Self:
        """Return this pill with a dot before its title, wide enough for both."""
        extra = LookDot.radius() * 2.0 + Scale.px(_DOT_GAP)
        high = ImVec2(self._high.x + extra, self._high.y)
        pill = type(self)(self._imgui, self._frame, self._title, self._low, high)
        pill._is_marked = True
        return pill

    @property
    def right(self) -> float:
        """The x this pill ends at — where the next one may start."""
        return self._high.x

    def hovered(self) -> bool:
        """Whether the mouse is inside this pill."""
        mouse = self._imgui.get_mouse_pos()  # an untyped ImVec2: no stubs to read it
        return bool(
            self._low.x <= mouse.x <= self._high.x
            and self._low.y <= mouse.y <= self._high.y
        )

    def paint(self, draw: Any, *, hovered: bool) -> None:
        """Outline the chip, fill it while hovered, and write its title."""
        imgui = self._imgui
        style = imgui.get_style()
        if hovered:
            fill = style.color_(imgui.Col_.header_hovered)
            draw.add_rect_filled(self._low, self._high, imgui.get_color_u32(fill))
        edge = style.color_(imgui.Col_.border)
        draw.add_rect(self._low, self._high, imgui.get_color_u32(edge))
        text = imgui.calc_text_size(self._title)
        left = self._low.x + Scale.px(_TEXT_PAD)
        if self._is_marked:
            middle = (self._low.y + self._high.y) * 0.5
            LookDot(imgui).paint(draw, left + LookDot.radius(), middle)
            left += LookDot.radius() * 2.0 + Scale.px(_DOT_GAP)
        draw.add_text(
            ImVec2(left, self._middle(text.y)),
            imgui.get_color_u32(style.color_(imgui.Col_.text)),
            self._title,
        )

    def restore(self, scenes: SceneReplica) -> None:
        """Take the frame out of the bar and bring it back to the front.

        A pill click is a user gesture like an applet's menu entry, so it goes
        through the same raise — restoring and focusing in one step.
        """
        scenes.raise_frame(self._frame.frame_id)

    def _middle(self, height: float) -> float:
        """Center an item of the given height vertically inside the pill."""
        return self._low.y + (self._high.y - self._low.y - height) * 0.5
