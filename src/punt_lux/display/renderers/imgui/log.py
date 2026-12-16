"""ImGuiLogRenderer — the ImGui adapter for the ``log`` element.

A ``LeafRenderer`` that paints a filter row and a scroll region of levelled
lines. Only the lines in view are submitted (``ListClipper``), so a log of tens of
thousands of lines costs a screenful a frame. The filter text, the minimum level
and whether the view follows the newest line are Display-local (DES-046): the
Hub never hears of them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.renderers.imgui.log_filter import LogFilter
from punt_lux.display.renderers.imgui.log_follow import LogFollow
from punt_lux.display.renderers.imgui.log_palette import LogPalette
from punt_lux.wire.model.elements.log import LogElement

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["ImGuiLogRenderer"]

_LEVEL_ITEMS = ("all levels", "info +", "warning +", "error")
_COMBO_WIDTH = 110.0
# A log in a window that fits its content asks for this many rows, so the view is
# never a sliver; a window with more room gives the rest to the log.
_NATURAL_ROWS = 16


@final
class ImGuiLogRenderer(LeafRenderer[LogElement]):
    """Paint a LogElement: filter row, clipped coloured lines, follow the newest."""

    __slots__ = ()

    def _paint_widget(self) -> None:
        """Paint the filter row and the scroll region of lines."""
        elem = self._elem
        state = self._factory.widget_state
        log_filter = LogFilter(state, elem.id)
        self._paint_filter_row(elem.id, log_filter)
        visible = log_filter.visible(elem.lines)
        if not imgui.begin_child(
            f"##log_{elem.id}",
            imgui.ImVec2(0.0, self._height(elem)),
            imgui.ChildFlags_.borders.value,
            imgui.WindowFlags_.horizontal_scrollbar.value,
        ):
            imgui.end_child()
            return
        try:
            # Read before painting: this frame's new lines must not look like
            # the user scrolling away from the bottom.
            pinned = LogFollow(state, elem.id).is_pinned(
                imgui.get_scroll_y(), imgui.get_scroll_max_y()
            )
            self._paint_lines(elem, visible)
            if elem.follow and pinned:
                imgui.set_scroll_here_y(1.0)
        finally:
            imgui.end_child()

    @staticmethod
    def _height(elem: LogElement) -> float:
        """Return the view's height: its natural rows, or the room the window has."""
        rows = min(max(len(elem.lines), 4), _NATURAL_ROWS)
        style = imgui.get_style()
        natural = rows * imgui.get_text_line_height_with_spacing()
        natural += 2.0 * style.window_padding.y
        return max(natural, imgui.get_content_region_avail().y)

    @staticmethod
    def _paint_filter_row(element_id: str, log_filter: LogFilter) -> None:
        """Paint the filter box and the minimum-level combo, storing their edits."""
        imgui.set_next_item_width(-_COMBO_WIDTH - imgui.get_style().item_spacing.x)
        changed, text = imgui.input_text_with_hint(
            f"##logfilter_{element_id}", "Filter...", log_filter.text
        )
        if changed:
            log_filter.set_text(text)
        imgui.same_line()
        imgui.set_next_item_width(_COMBO_WIDTH)
        moved, rank = imgui.combo(
            f"##loglevel_{element_id}", log_filter.min_rank, list(_LEVEL_ITEMS)
        )
        if moved:
            log_filter.set_min_rank(rank)

    @staticmethod
    def _paint_lines(elem: LogElement, visible: Sequence[int]) -> None:
        """Submit only the visible window of ``visible`` through a list clipper."""
        clipper = imgui.ListClipper()
        clipper.begin(len(visible))
        while clipper.step():
            for slot in range(clipper.display_start, clipper.display_end):
                line = elem.lines[visible[slot]]
                imgui.push_style_color(
                    imgui.Col_.text.value, LogPalette.color(line.level)
                )
                imgui.text_unformatted(line.text)
                imgui.pop_style_color()
