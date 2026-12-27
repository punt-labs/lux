"""Clip a run of equal rows inside a table cell, where ImGui's clipper cannot run."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from imgui_bundle import imgui

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["CellRows"]


@final
class CellRows:
    """A run of equal rows in a table cell, of which only those in view are drawn.

    ``ListClipper`` counts table rows, so it asserts when the rows it is given
    share one cell, as everything in a columns group does.
    """

    @classmethod
    def spans(cls, count: int) -> Iterator[tuple[int, int]]:
        """Yield the ``[first, last)`` rows to paint, holding the room of the rest.

        The caller paints each yielded run before asking for the next, because
        the room after it is held only then.
        """
        line = imgui.get_text_line_height_with_spacing()
        top = imgui.get_cursor_screen_pos().y
        clip = imgui.get_window_draw_list()
        # A row beyond each edge, so a partly shown row is never left out.
        above = int((clip.get_clip_rect_min().y - top) // line) - 1
        below = int((clip.get_clip_rect_max().y - top) // line) + 2
        first, last = max(0, above), min(count, below)
        if first >= last:
            cls._hold(count, line)
            return
        cls._hold(first, line)
        yield first, last
        cls._hold(count - last, line)

    @staticmethod
    def _hold(rows: int, line: float) -> None:
        if rows:
            spacing = imgui.get_style().item_spacing.y
            imgui.dummy(imgui.ImVec2(0.0, rows * line - spacing))
