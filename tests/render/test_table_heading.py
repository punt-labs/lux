"""A column heading sits where its column's cells sit, on real ImGui.

What is read back is the drawn frame: the glyph quads and the sort arrow in
ImGui's draw lists. A heading and a cell that end in the same character have the
same ink edge when they are aligned.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.table import ImGuiTableRenderer
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.elements.table_flags import TableFlags
from punt_lux.wire.model.elements.table_style import Align, TableStyle

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

_GAP = 24.0  # glyphs further apart than this belong to different columns


@dataclass(frozen=True, slots=True)
class _Ink:
    """The left and right edges of one column's drawn text."""

    left: float
    right: float

    @property
    def centre(self) -> float:
        return (self.left + self.right) / 2.0


@dataclass(frozen=True, slots=True)
class _Drawn:
    """Heading ink, cell ink and sort-arrow x positions of a two-column table."""

    headings: tuple[_Ink, ...]
    cells: tuple[_Ink, ...]
    arrow: tuple[float, ...]

    @classmethod
    def read(cls) -> _Drawn:
        """Read the frame just rendered: one header line over one body row."""
        data = imgui.get_draw_data()
        # The scrolling table draws into its own child list, after the title.
        drawn = list(data.cmd_lists)[-1].vtx_buffer
        white = imgui.get_io().fonts.tex_uv_white_pixel
        textured = [
            v
            for v in (drawn[i] for i in range(len(drawn)))
            if (v.uv.x, v.uv.y) != (white.x, white.y)
        ]
        # The sort arrow is a stroked line: its texture row has a clear fringe,
        # which no glyph quad has.
        stroke = {v.uv.y for v in textured if v.col >> 24 == 0}
        glyphs = [(v.pos.x, v.pos.y) for v in textured if v.uv.y not in stroke]
        solid = [(v.pos.x, v.pos.y) for v in textured if v.uv.y in stroke]
        top = min(y for _, y in glyphs)
        line = top + imgui.get_text_line_height()
        return cls(
            cls._columns(x for x, y in glyphs if y <= line),
            cls._columns(x for x, y in glyphs if y > line),
            tuple(x for x, y in solid if y <= line),
        )

    @staticmethod
    def _columns(xs: Iterable[float]) -> tuple[_Ink, ...]:
        ordered = sorted(xs)
        runs: list[list[float]] = [[ordered[0]]]
        for x in ordered[1:]:
            if x - runs[-1][-1] > _GAP:
                runs.append([])
            runs[-1].append(x)
        return tuple(_Ink(run[0], run[-1]) for run in runs)


def _drawn(
    frame: Callable[[Callable[[], None]], None], align: Align, *, sortable: bool
) -> _Drawn:
    """Paint a two-column table with both columns ``align`` and read it back."""
    elem = TableElement(
        id="t",
        columns=("Task", "Time 8"),
        rows=(("T", "8"),),
        column_widths=(1.0, 1.0),
        style=TableStyle(column_align=(align, align)),
        flags=TableFlags.from_wire(["sortable"] if sortable else []),
    )
    factory = MagicMock()
    factory.widget_state = WidgetState(TableStates())
    renderer = ImGuiTableRenderer(elem, cast("ImGuiRendererFactory", factory))
    for _ in range(3):
        frame(renderer.paint)
    return _Drawn.read()


@pytest.mark.parametrize("sortable", [False, True])
class TestHeadingFollowsItsColumn:
    def test_a_right_aligned_heading_ends_where_its_cells_end(
        self, frame: Callable[[Callable[[], None]], None], sortable: bool
    ) -> None:
        drawn = _drawn(frame, "right", sortable=sortable)
        assert drawn.headings[1].right == pytest.approx(drawn.cells[1].right, abs=0.5)

    def test_a_centred_heading_shares_its_cells_centre(
        self, frame: Callable[[Callable[[], None]], None], sortable: bool
    ) -> None:
        drawn = _drawn(frame, "center", sortable=sortable)
        for heading, cell in zip(drawn.headings, drawn.cells, strict=True):
            assert heading.centre == pytest.approx(cell.centre, abs=1.5)

    def test_a_left_aligned_heading_starts_where_its_cells_start(
        self, frame: Callable[[Callable[[], None]], None], sortable: bool
    ) -> None:
        drawn = _drawn(frame, "left", sortable=sortable)
        assert drawn.headings[0].left == pytest.approx(drawn.cells[0].left, abs=0.5)


@pytest.mark.parametrize("align", ["right", "center"])
def test_an_aligned_heading_stays_clear_of_the_sort_arrow(
    frame: Callable[[Callable[[], None]], None], align: Align
) -> None:
    drawn = _drawn(frame, align, sortable=True)
    assert drawn.arrow
    assert min(drawn.arrow) >= drawn.headings[0].right
    assert max(drawn.arrow) < drawn.headings[1].left
