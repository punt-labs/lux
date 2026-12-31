"""Show the whole of a heading that a document's contents list cuts off."""

from __future__ import annotations

import ctypes
from typing import Self, final

import imgui_bundle
import numpy as np
from imgui_bundle import imgui

__all__ = ["ContentsTip"]

type _Vertices = np.ndarray[tuple[int], np.dtype[np.void]]


@final
class DrawnList:
    """A contents list as rich_md drew it, which is all it says about its rows."""

    _window: imgui.internal.Window
    # A copy of the list's vertices, read as one block: hundreds of rows' worth
    # of glyphs are too many to fetch one at a time on every frame.
    _vertices: _Vertices
    __slots__ = ("_vertices", "_window")

    def __new__(cls, window: imgui.internal.Window) -> Self:
        self = super().__new__(cls)
        drawn = window.draw_list.vtx_buffer
        uv, pos = imgui.VERTEX_BUFFER_UV_OFFSET, imgui.VERTEX_BUFFER_POS_OFFSET
        layout = np.dtype(
            {
                "names": ["x", "y", "u", "v", "col"],
                "formats": ["f4", "f4", "f4", "f4", "u4"],
                "offsets": [pos, pos + 4, uv, uv + 4, imgui.VERTEX_BUFFER_COL_OFFSET],
                "itemsize": imgui.VERTEX_SIZE,
            }
        )
        block = ctypes.string_at(drawn.data_address(), drawn.size() * imgui.VERTEX_SIZE)
        self._window = window
        self._vertices = np.frombuffer(block, dtype=layout)
        return self

    def cut_row(self, headings: list[str]) -> str:
        """Return the heading under the pointer if its row cuts it, else nothing."""
        top, height = self._lit()
        words = self._drawn_in(imgui.Col_.text)
        words = words[(words["y"] >= top) & (words["y"] <= top + height)]
        if not words.size or self._is_searching():
            return ""
        # Rows are as tall as their highlight, under one row of tabs.
        first = self._window.dc.cursor_start_pos.y + imgui.get_frame_height()
        row = round((top - first) / height)
        if not 0 <= row < len(headings) or not self._spells(words, headings[row]):
            return ""
        return headings[row] if self._is_cut(words, headings[row]) else ""

    def _is_cut(self, words: _Vertices, heading: str) -> bool:
        """Report whether the row's words run past the edge of the list.

        Judged from what was drawn: the list's font is not the one a width could
        be measured in here. A glyph wholly past the edge is not drawn at all,
        so letters can be missing with the last one drawn just short of it.
        """
        right = self._window.inner_clip_rect.max.x
        last = float(words["x"].max())
        missing = words.size // 4 < len("".join(heading.split()))
        return last > right or (missing and last > right - imgui.get_font_size())

    @staticmethod
    def _spells(words: _Vertices, heading: str) -> bool:
        """Report whether the glyphs drawn on a row are the start of ``heading``.

        Counting rows trusts how rich_md lays them out; reading the letters back
        is what keeps a changed layout from naming the wrong heading. The list's
        font is not to hand, so the check is that glyphs and letters pair off:
        one picture for each letter and one letter for each picture.
        """
        corners = words[::4]  # a glyph is four vertices, the top left first
        drawn = list(zip(corners["u"].tolist(), corners["v"].tolist(), strict=True))
        letters = [c for c in heading if not c.isspace()][: len(drawn)]
        if len(letters) != len(drawn):
            return False
        pairs = set(zip(drawn, letters, strict=True))
        return len(pairs) == len(set(drawn)) == len(set(letters))

    def _lit(self) -> tuple[float, float]:
        """Return the top and height of the highlight under the pointer, else zeros.

        A theme may light the current section in the hover colour, so only the
        band around the pointer counts.
        """
        pointer = imgui.get_mouse_pos().y
        ys = self._drawn_in(imgui.Col_.header_hovered)["y"]
        above, below = ys[ys <= pointer], ys[ys >= pointer]
        if not above.size or not below.size:
            return 0.0, 0.0
        top = float(above.max())
        height = float(below.min()) - top
        # Taller than a row is the gap between two lit rows.
        return (top, height) if 0 < height < 2 * imgui.get_frame_height() else (0, 0)

    def _drawn_in(self, color: imgui.Col_) -> _Vertices:
        ink = imgui.get_color_u32(color.value)
        found: _Vertices = self._vertices[self._vertices["col"] == ink]
        return found

    def _is_searching(self) -> bool:
        """Report the Search tab, whose rows are matches rather than headings.

        The chosen tab is the one filled in a selected-tab colour, so Contents
        is showing when that fill reaches into the first tab's place.
        """
        start = self._window.dc.cursor_start_pos
        edge = start.x + imgui.calc_text_size("Contents").x
        below = start.y + imgui.get_frame_height()
        chosen = (imgui.Col_.tab_selected, imgui.Col_.tab_dimmed_selected)
        return not any(
            ((fill["x"] < edge) & (fill["y"] < below)).any()
            for fill in map(self._drawn_in, chosen)
        )


@final
class ContentsTip:
    """The whole of a heading that a document's contents list cuts off."""

    _elem_id: str
    _max_level: int
    __slots__ = ("_elem_id", "_max_level")

    def __new__(cls, elem_id: str, max_level: int) -> Self:
        self = super().__new__(cls)
        self._elem_id = elem_id
        self._max_level = max_level
        return self

    def show(self) -> None:
        """Show a tooltip when the pointer is on a heading too long for its row.

        Call just after the document is drawn, in the window that holds it.
        """
        context = imgui.get_current_context()
        # ImGui types the hovered window as present; there is often none.
        window = context and context.hovered_window
        if not window or not self._is_list(window):
            return
        heading = DrawnList(window).cut_row(self._headings())
        if heading and imgui.begin_tooltip():
            imgui.text_unformatted(heading)
            imgui.end_tooltip()

    def _headings(self) -> list[str]:
        """Return the headings the list shows, in its order."""
        return [
            heading.text
            for heading in imgui_bundle.rich_md.last_render_headings()
            if heading.level <= self._max_level
        ]

    def _is_list(self, window: imgui.internal.Window) -> bool:
        """Report whether ``window`` holds this document's contents list."""
        here = imgui.internal.get_current_window().name
        parent = window.parent_window
        kind = window.name.rsplit("/", 1)[-1]
        # The side panel, or the drop-down that stands for it on a narrow page.
        return kind.startswith(("##toc", "##Combo")) and bool(
            parent and parent.name.startswith(f"{here}/{self._elem_id}_")
        )
