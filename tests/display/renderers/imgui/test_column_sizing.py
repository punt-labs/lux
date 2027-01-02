"""Tests for ColumnSizing: how each child's column is sized in a columns group."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.renderers.imgui.button import ImGuiButtonRenderer
from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing
from punt_lux.display.theme.scale import Scale
from punt_lux.wire.model.elements import (
    ButtonElement,
    CheckboxElement,
    ComboElement,
    DrawElement,
    GroupElement,
    TableElement,
    TextElement,
)
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.wire.model.elements.element_union import Element


def _server() -> RenderLoop:
    raw_dir = tempfile.mkdtemp(prefix="lux-")
    return RenderLoop(socket_path=str(Path(raw_dir) / "display.sock"))


class TestColumnSizing:
    """The Display's renderers decide how each child's column is sized."""

    @pytest.mark.parametrize(
        ("element", "expected"),
        [
            (ButtonElement(id="b", label="Go"), ColumnSizing.FIT),
            (CheckboxElement(id="c", label="On"), ColumnSizing.FIT),
            (TextElement(id="t", content="x"), ColumnSizing.STRETCH),
            (GroupElement(id="g"), ColumnSizing.STRETCH),
            (ComboElement(id="p", label="Voice", items=["a"]), ColumnSizing.STRETCH),
            (ComboElement(id="q", label="", items=["a"]), ColumnSizing.FILL),
        ],
        ids=["button", "checkbox", "text", "group", "labelled-combo", "bare-combo"],
    )
    def test_the_factory_sizes_each_kinds_column(
        self, element: Element, expected: ColumnSizing
    ) -> None:
        factory = _server()._imgui_renderer_factory
        assert ColumnSizing.of(factory(element)) is expected


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    popups.untile()
    yield popups
    popups.destroy()


class TestOneQuestionAFrame:
    """A columns group measures each child once in each frame it paints."""

    def test_a_buttons_width_is_asked_for_once(
        self, display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[float] = []
        measure = ImGuiButtonRenderer.min_width_ems

        def count(renderer: ImGuiButtonRenderer) -> float:
            asked.append(measure(renderer))
            return asked[-1]

        monkeypatch.setattr(ImGuiButtonRenderer, "min_width_ems", count)
        button = {"kind": "button", "id": "b", "label": "Run"}
        row = {"kind": "group", "id": "g", "layout": "columns", "children": [button]}
        display.show_wire("f", row)
        display.frames(6)
        asked.clear()

        display.frames(1)

        assert len(asked) == 1


class TestDrawingColumns:
    """A content-sized window gives a drawing's column the drawing's own width."""

    @pytest.mark.parametrize("scale", [1.0, 1.4])
    def test_drawings_sit_side_by_side_at_any_text_size(
        self,
        display: RealImguiPopups,
        monkeypatch: pytest.MonkeyPatch,
        scale: float,
    ) -> None:
        rects: dict[str, tuple[float, float]] = {}
        paint = DrawElement.render

        def record(elem: DrawElement) -> None:
            paint(elem)
            lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            rects[elem.id] = (lo.x, hi.x)

        monkeypatch.setattr(DrawElement, "render", record)
        drawings: list[dict[str, object]] = [
            {"kind": "draw", "id": name, "width": 120, "height": 120, "commands": []}
            for name in ("a", "b", "c")
        ]
        row = {
            "kind": "group",
            "id": "row",
            "layout": "columns",
            "children": drawings,
        }
        display.font_scale(scale)
        with Scale.at(scale):
            display.show_wire("board", row, flags={"auto_resize": True})
            display.frames(6)
            padding = imgui.get_style().cell_padding.x

        gaps = [rects[b][0] - rects[a][1] for a, b in (("a", "b"), ("b", "c"))]
        assert all(
            rects[n][1] - rects[n][0] == pytest.approx(120 * scale, abs=1)
            for n in "abc"
        )
        assert all(0 <= gap <= 3 * padding for gap in gaps), gaps


class TestDrawingBesideAStretchingColumn:
    """With room for every need, a drawing's column is its painted width."""

    @pytest.fixture
    def rects(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, tuple[float, float]]:
        found: dict[str, tuple[float, float]] = {}
        for kind in (DrawElement, TableElement):

            def record(elem: Element, paint: Callable[..., None] = kind.render) -> None:
                paint(elem)
                lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
                found[elem.id] = (lo.x, hi.x)

            monkeypatch.setattr(kind, "render", record)
        return found

    @staticmethod
    def _row(*children: dict[str, object]) -> dict[str, object]:
        return {
            "kind": "group",
            "id": "row",
            "layout": "columns",
            "children": list(children),
        }

    @staticmethod
    def _drawing(name: str, width: int) -> dict[str, object]:
        return {
            "kind": "draw",
            "id": name,
            "width": width,
            "height": 100,
            "commands": [],
        }

    @staticmethod
    def _table() -> dict[str, object]:
        return {
            "kind": "table",
            "id": "t",
            "columns": ["Host", "State"],
            "rows": [["build-01.example.com", "running"]],
        }

    def test_the_table_takes_what_the_drawing_does_not_paint(
        self, display: RealImguiPopups, rects: dict[str, tuple[float, float]]
    ) -> None:
        row = self._row(self._drawing("d", 300), self._table())
        display.show_wire("f", row, size=(760, 320))
        display.frames(6)

        padding = imgui.get_style().cell_padding.x
        assert rects["d"][1] - rects["d"][0] == pytest.approx(300, abs=1)
        assert rects["t"][0] - rects["d"][1] <= 3 * padding, rects

    def test_a_frame_too_narrow_shares_as_if_the_drawing_had_no_width(
        self, display: RealImguiPopups, rects: dict[str, tuple[float, float]]
    ) -> None:
        row = self._row(self._drawing("d", 1200), self._table())
        display.show_wire("f", row, size=(760, 320))
        display.frames(6)

        left = rects["d"][0]
        assert rects["t"][0] - left == pytest.approx((760 - left) / 2, abs=20), rects

    def test_drawings_alone_share_a_wide_frame_equally(
        self, display: RealImguiPopups, rects: dict[str, tuple[float, float]]
    ) -> None:
        row = self._row(self._drawing("a", 300), self._drawing("b", 100))
        display.show_wire("f", row, size=(900, 320))
        display.frames(6)

        start = rects["a"][0]
        assert rects["b"][0] - start == pytest.approx((900 - start) / 2, abs=20), rects

    def test_unequal_drawings_sit_side_by_side_in_a_self_sizing_frame(
        self, display: RealImguiPopups, rects: dict[str, tuple[float, float]]
    ) -> None:
        row = self._row(self._drawing("a", 300), self._drawing("b", 100))
        display.show_wire("f", row, flags={"auto_resize": True})
        display.frames(6)

        assert rects["a"][1] - rects["a"][0] == pytest.approx(300, abs=1)
        assert rects["b"][1] - rects["b"][0] == pytest.approx(100, abs=1)
        assert rects["b"][0] >= rects["a"][1]

    def test_a_self_sizing_frame_settles(
        self, display: RealImguiPopups, rects: dict[str, tuple[float, float]]
    ) -> None:
        row = self._row(self._drawing("d", 300), self._table())
        display.show_wire("f", row, flags={"auto_resize": True})
        display.frames(8)
        widths = set()
        for _ in range(20):
            display.frames(1)
            widths.add(display.frame_window("f").size.x)

        assert len(widths) == 1, widths

    def test_an_auto_resize_row_in_a_tile_shares_the_tiles_width(
        self, display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cells: list[float] = []
        paint = TableElement.render

        def record(elem: TableElement) -> None:
            cells.append(imgui.get_content_region_avail().x)
            paint(elem)

        monkeypatch.setattr(TableElement, "render", record)
        display.layout.toggle_tiling()
        row = self._row(self._drawing("d", 300), self._table())
        display.show_wire("f", row, flags={"auto_resize": True})
        display.frames(8)

        assert cells[-1] >= display.frame_window("f").size.x - 300 - 40, cells[-1]
