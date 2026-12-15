"""A columns group lays full-width children side by side inside its window.

Driven through a REAL headless ImGui context and the production
``RenderLoop``: the defect is in how ImGui measures a child, which a faked ImGui
cannot show. A child that sizes itself to the window pushed the next one off
the right edge when the columns were placed with ``same_line``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

import pytest
from imgui_bundle import imgui, implot

from punt_lux.display.renderers.imgui.table_row_painter import TableRowPainter
from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.input_text import InputTextElement
from punt_lux.wire.model.elements.plot import PlotElement
from punt_lux.wire.model.elements.text import TextElement
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

_FRAME = "columns-frame"


class _Rect(NamedTuple):
    """One painted child's item rectangle and its window's right edge."""

    left: float
    right: float
    window_left: float
    window_right: float


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    implot.create_context()
    yield popups
    implot.destroy_context()
    popups.destroy()


def _record_rects(
    monkeypatch: pytest.MonkeyPatch, kind: type[Element]
) -> dict[str, _Rect]:
    """Record each painted ``kind``'s item rect, keyed by element id."""
    seen: dict[str, _Rect] = {}
    paint = kind.render

    def record(elem: Element) -> None:
        paint(elem)
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        seen[elem.id] = _Rect(lo.x, hi.x, pos.x, pos.x + size.x)

    monkeypatch.setattr(kind, "render", record)
    return seen


@pytest.fixture
def rects(monkeypatch: pytest.MonkeyPatch) -> dict[str, _Rect]:
    return _record_rects(monkeypatch, InputTextElement)


@pytest.fixture
def text_rects(monkeypatch: pytest.MonkeyPatch) -> dict[str, _Rect]:
    return _record_rects(monkeypatch, TextElement)


@pytest.fixture
def plot_rects(monkeypatch: pytest.MonkeyPatch) -> dict[str, _Rect]:
    return _record_rects(monkeypatch, PlotElement)


def _input(element_id: str) -> dict[str, object]:
    return {"kind": "input_text", "id": element_id, "label": element_id}


def _columns(*children: Mapping[str, object]) -> dict[str, object]:
    return {
        "kind": "group",
        "id": "cols",
        "layout": "columns",
        "children": list(children),
    }


_CARDS = ("alpha", "beta", "gamma")


def _dashboard() -> dict[str, object]:
    """The metrics row of the dashboard skill: one rows-group card per metric."""
    cards = [
        {
            "kind": "group",
            "id": f"card-{name}",
            "layout": "rows",
            "children": [
                {"kind": "text", "id": f"{name}-label", "content": name},
                {"kind": "text", "id": f"{name}-value", "content": "42"},
            ],
        }
        for name in _CARDS
    ]
    return _columns(*cards)


def _dashboard_elements() -> list[dict[str, object]]:
    """The skill's dashboard: metrics row, chart, five-row table."""
    series = [{"label": "closed", "type": "line", "x": [1, 2, 3], "y": [2, 4, 3]}]
    return [
        _dashboard(),
        {"kind": "separator"},
        {"kind": "plot", "id": "trend", "title": "Trend", "series": series},
        {
            "kind": "table",
            "id": "recent",
            "columns": ["ID", "Title", "Status"],
            "rows": [[f"ISS-{n}", f"Issue {n}", "Open"] for n in range(5)],
            "flags": ["borders", "row_bg"],
        },
    ]


class TestColumnsGroupGeometry:
    def test_every_child_lies_inside_the_window(
        self, display: RealImguiPopups, rects: dict[str, _Rect]
    ) -> None:
        display.show_wire(_FRAME, _columns(_input("a"), _input("b"), _input("c")))
        display.frames(3)
        assert {k: r.right <= r.window_right for k, r in rects.items()} == {
            "a": True,
            "b": True,
            "c": True,
        }

    def test_two_plots_are_both_inside_the_window(
        self, display: RealImguiPopups, plot_rects: dict[str, _Rect]
    ) -> None:
        series = [{"label": "y", "type": "line", "x": [1, 2, 3], "y": [3, 1, 2]}]
        plots = [
            {"kind": "plot", "id": name, "title": name, "series": series}
            for name in ("left", "right")
        ]
        display.show_wire(_FRAME, _columns(*plots))
        display.frames(3)
        assert {k: r.right <= r.window_right for k, r in plot_rects.items()} == {
            "left": True,
            "right": True,
        }

    def test_dashboard_metric_cards_each_take_their_own_third(
        self, display: RealImguiPopups, text_rects: dict[str, _Rect]
    ) -> None:
        display.show_wire(_FRAME, _dashboard())
        display.frames(3)
        value = text_rects["alpha-value"]
        third = (value.window_right - value.window_left) / 3
        starts = [text_rects[f"{n}-value"].left for n in _CARDS]
        assert [
            start > value.window_left + k * third * 0.9
            for k, start in enumerate(starts)
        ] == [True, True, True]

    def test_dashboard_shows_every_row_of_its_table(
        self, display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        painted: set[int] = set()
        visible = TableRowPainter._visible_indices

        def spy(count: int, *, ensure: int = -1) -> Iterator[int]:
            for index in visible(count, ensure=ensure):
                painted.add(index)
                yield index

        monkeypatch.setattr(TableRowPainter, "_visible_indices", staticmethod(spy))
        display.show_wire(_FRAME, *_dashboard_elements(), size=(750, 600))
        display.frames(2)
        painted.clear()
        display.frames(1)
        assert painted == {0, 1, 2, 3, 4}

    def test_empty_columns_group_paints_nothing_and_balances_the_stack(
        self, display: RealImguiPopups
    ) -> None:
        display.show_wire(_FRAME, _columns(), _input("after"))
        display.frames(3)
        assert imgui.get_current_context().current_table is None
