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
    def spans(
        cls, count: int, unseen: tuple[int, ...] = ()
    ) -> Iterator[tuple[int, int]]:
        """Yield the ``[first, last)`` runs to paint, holding the room of the rest.

        The caller paints each yielded run before asking for the next, because
        the room after it is held only then.

        Args:
            count: How many rows there are.
            unseen: Rows to paint even when they are out of view.
        """
        line = imgui.get_text_line_height_with_spacing()
        top = imgui.get_cursor_screen_pos().y
        clip = imgui.get_window_draw_list()
        # A row beyond each edge, so a partly shown row is never left out.
        above = int((clip.get_clip_rect_min().y - top) // line) - 1
        below = int((clip.get_clip_rect_max().y - top) // line) + 2
        first, last = max(0, above), min(count, below)
        runs = [(row, row + 1) for row in unseen]
        if first < last:
            runs.append((first, last))
        done = 0
        for start, stop in sorted(runs):
            if stop <= done:
                continue
            start = max(start, done)
            cls._skip(start - done, line)
            yield start, stop
            done = stop
        cls._skip(count - done, line)

    @staticmethod
    def _skip(rows: int, line: float) -> None:
        if rows:
            spacing = imgui.get_style().item_spacing.y
            imgui.dummy(imgui.ImVec2(0.0, rows * line - spacing))
