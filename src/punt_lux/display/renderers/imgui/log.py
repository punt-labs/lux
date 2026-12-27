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

from punt_lux.display.live_context import LiveContext
from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.renderers.imgui.log_filter import LogFilter
from punt_lux.display.renderers.imgui.log_follow import LogFollow
from punt_lux.display.renderers.imgui.log_palette import LogPalette
from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.wire.model.elements.log import LogElement

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["ImGuiLogRenderer"]

_LEVEL_ITEMS = ("all levels", "info +", "warning +", "error")
_COMBO_WIDTH = 110.0
# A log in a window that fits its content asks for this many rows, so the view is
# never a sliver; a window with more room gives the rest to the log.
_NATURAL_ROWS = 16
_NATURAL_COLUMNS = 80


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
        self._paint_status(log_filter, len(visible), len(elem.lines))
        # A box of lines is not a control: it takes the frames' border.
        edge = WornPalette.current().border
        imgui.push_style_color(imgui.Col_.border, edge.as_tuple())
        is_open = imgui.begin_child(
            f"##log_{elem.id}",
            self._size(elem, room_below=self._factory.arrival.log_room.fills(elem)),
            imgui.ChildFlags_.borders.value,
            imgui.WindowFlags_.horizontal_scrollbar.value,
        )
        imgui.pop_style_color()
        if not is_open:
            imgui.end_child()
            return
        try:
            self._paint_view(elem, visible, LogFollow(state, elem.id))
        finally:
            imgui.end_child()

    def _paint_view(
        self, elem: LogElement, visible: Sequence[int], follow: LogFollow
    ) -> None:
        """Paint the lines inside the open scroll region and keep it on the newest."""
        # Read before painting: this frame's new lines must not look like
        # the user scrolling away from the bottom.
        pinned = follow.is_pinned(imgui.get_scroll_y(), imgui.get_scroll_max_y())
        self._paint_lines(elem, visible)
        if elem.follow and pinned:
            imgui.set_scroll_here_y(1.0)

    @classmethod
    def _paint_status(cls, log_filter: LogFilter, shown: int, total: int) -> None:
        """Say how many lines an active filter leaves, or why none are shown."""
        if log_filter.is_active:
            imgui.text_disabled(cls._status(log_filter, shown, total))

    @staticmethod
    def _status(log_filter: LogFilter, shown: int, total: int) -> str:
        """Return the status line for a filter that leaves ``shown`` of ``total``."""
        if shown:
            return f"showing {shown:,} of {total:,} lines"
        quoted = f' "{log_filter.text}"' if log_filter.text else ""
        return f"no lines match{quoted} at {_LEVEL_ITEMS[log_filter.min_rank]}"

    @staticmethod
    def _size(elem: LogElement, *, room_below: bool) -> imgui.ImVec2:
        """Return the view's size: its natural rows, or all the room if it is last.

        The height is the room left only when nothing is painted below the log.
        In a tile it is exactly that room, so the log alone scrolls, unless the
        room is too little to read.
        The width is the room a table cell gives. Outside a table nothing gives a
        width to a window that fits its content, so the view asks for 80 columns
        and a wider window gives it more.
        """
        style = imgui.get_style()
        line = imgui.get_text_line_height_with_spacing()
        pad = 2.0 * style.window_padding.y
        height = min(max(len(elem.lines), 4), _NATURAL_ROWS) * line + pad
        room = imgui.get_content_region_avail()
        if room_below:
            is_bound = LiveContext().is_in_tile and room.y >= 4 * line + pad
            height = room.y if is_bound else max(height, room.y)
        width = room.x
        if ImGuiLogRenderer._asks_for_width():
            width = max(width, ImGuiLogRenderer._natural_width())
        return imgui.ImVec2(width, height)

    @staticmethod
    def _asks_for_width() -> bool:
        """Report whether nothing has given this view a width.

        A table cell gives one, and so does a window that is not sizing itself to
        its content: a tile is as wide as the layout made it.
        """
        context = LiveContext()
        return context.is_fitting_content and not context.is_in_table

    @staticmethod
    def _natural_width() -> float:
        """Return the width of an 80-column line with its padding and scrollbar."""
        style = imgui.get_style()
        width = imgui.calc_text_size("0" * _NATURAL_COLUMNS).x
        return width + 2.0 * style.window_padding.x + style.scrollbar_size

    def min_width_ems(self) -> float:
        """Return the width, in text lines, a column holding this log needs."""
        return _NATURAL_COLUMNS / 2.0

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
