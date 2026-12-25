# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportMissingModuleSource=false
"""The strip along the bottom edge holding one pill per docked frame.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs. It is handed in
rather than imported so the bar paints into the caller's frame.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from imgui_bundle import ImVec2

from punt_lux.display.dock_pill import DockPill
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.scale import Scale

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.replica.address_rendering import AddressRendering

__all__ = ["DockBar"]

_PILL_SIDE = 10.0  # from the bar's ends
_PILL_TOP = 5.0  # leaves a 20 px chip in the 30 px bar
_PILL_GAP = 6.0


@final
class DockBar:
    """Lay docked frames out as pills, and restore the one that was clicked.

    The bar is drawn on ImGui's foreground draw list so it stays visible whatever
    the window stacking is. What each pill looks like and where its edges are is
    :class:`~punt_lux.display.dock_pill.DockPill`'s; what the strip holds and in
    what order is here.

    Every docked frame gets a pill, and only a docked frame does: the pill is the
    dock's affordance for restoring what the user minimized.
    """

    _imgui: Any  # the caller's imgui module; imgui_bundle ships no type stubs
    _scenes: SceneReplica
    _addressing: AddressRendering
    __slots__ = ("_addressing", "_imgui", "_scenes")

    @staticmethod
    def height() -> float:
        """Return the bar's height at the worn scale."""
        return Scale.px(LuxTheme.BAR_HEIGHT)

    def __new__(
        cls, imgui: Any, scenes: SceneReplica, addressing: AddressRendering
    ) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._scenes = scenes
        self._addressing = addressing
        return self

    def render(self, *, any_frame_hovered: bool) -> None:
        """Paint the bar and restore any frame whose pill was clicked.

        *any_frame_hovered* is True when the mouse is over a visible frame
        window, which suppresses pill clicks: a frame overlapping the bar would
        otherwise restore a different frame out from under the click.
        """
        docked = self._scenes.docked_frames()
        if not docked:
            return
        viewport = self._imgui.get_main_viewport()
        top = viewport.pos.y + viewport.size.y - self.height()
        self._paint_chrome(left=viewport.pos.x, top=top, width=viewport.size.x)
        self._paint_pills(
            docked,
            ImVec2(viewport.pos.x + Scale.px(_PILL_SIDE), top + Scale.px(_PILL_TOP)),
            viewport.pos.x + viewport.size.x - Scale.px(_PILL_SIDE),
            clickable=self._clickable(any_frame_hovered=any_frame_hovered),
        )

    def _clickable(self, *, any_frame_hovered: bool) -> bool:
        """Report whether this frame's click belongs to the dock bar.

        The obvious `is_window_hovered(any_window)` guard is always true here —
        `dock_space_over_viewport` covers the whole viewport — so the caller's
        explicit hover flag is what decides.
        """
        imgui = self._imgui
        return bool(
            imgui.is_mouse_clicked(imgui.MouseButton_.left)
            and not imgui.is_any_item_hovered()
            and not any_frame_hovered
        )

    def _paint_chrome(self, *, left: float, top: float, width: float) -> None:
        """Fill the bar's background and rule its top edge, in theme colours."""
        imgui = self._imgui
        draw = imgui.get_foreground_draw_list()
        style = imgui.get_style()
        draw.add_rect_filled(
            ImVec2(left, top),
            ImVec2(left + width, top + self.height()),
            imgui.get_color_u32(style.color_(imgui.Col_.menu_bar_bg)),
        )
        # A filled strip, not a line: a line is smoothed across two pixel rows.
        draw.add_rect_filled(
            ImVec2(left, top),
            ImVec2(left + width, top + Scale.px(1.0)),
            imgui.get_color_u32(style.color_(imgui.Col_.separator)),
        )

    def _paint_pills(
        self, docked: list[Frame], anchor: ImVec2, max_x: float, *, clickable: bool
    ) -> None:
        """Lay pills out left to right, ellipsizing once they run out of room."""
        imgui = self._imgui
        draw = imgui.get_foreground_draw_list()
        height = self.height() - Scale.px(_PILL_TOP) * 2.0
        pill_x = anchor.x

        for frame in docked:
            pill = DockPill.at(
                imgui,
                frame,
                self._addressing.frame_title(frame),
                ImVec2(pill_x, anchor.y),
                height,
            )
            if pill.right > max_x:
                self._paint_ellipsis(draw, ImVec2(pill_x, anchor.y), height)
                return
            hovered = pill.hovered()
            pill.paint(draw, hovered=hovered)
            if hovered and clickable:
                pill.restore(self._scenes)
            pill_x = pill.right + Scale.px(_PILL_GAP)

    def _paint_ellipsis(self, draw: Any, anchor: ImVec2, height: float) -> None:
        """Say that pills were left out, where the next one would have gone."""
        imgui = self._imgui
        text = imgui.calc_text_size("...")
        draw.add_text(
            ImVec2(anchor.x, anchor.y + (height - text.y) * 0.5),
            imgui.get_color_u32(imgui.get_style().color_(imgui.Col_.text)),
            "...",
        )
