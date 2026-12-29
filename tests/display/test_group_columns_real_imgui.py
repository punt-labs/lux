"""A columns group lays full-width children side by side inside its window.

Driven through a REAL headless ImGui context and the production
``RenderLoop``: the defect is in how ImGui measures a child, which a faked ImGui
cannot show. A child that sizes itself to the window pushed the next one off
the right edge when the columns were placed with ``same_line``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, cast

import pytest
from imgui_bundle import imgui, implot

from punt_lux.display.renderers.imgui.table_row_painter import TableRowPainter
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.checkbox import CheckboxElement
from punt_lux.wire.model.elements.combo import ComboElement
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.elements.group import GroupElement
from punt_lux.wire.model.elements.input_text import InputTextElement
from punt_lux.wire.model.elements.plot import PlotElement
from punt_lux.wire.model.elements.text import TextElement
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

_FRAME = "columns-frame"
_SKILL = (
    Path(__file__).parents[2] / "plugin" / "skills" / "scene-dashboard" / "SKILL.md"
)


class _Rect(NamedTuple):
    """One painted child's item rectangle and its window's right edge."""

    left: float
    right: float
    window_left: float
    window_right: float


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    popups.untile()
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
def combo_rects(monkeypatch: pytest.MonkeyPatch) -> dict[str, _Rect]:
    return _record_rects(monkeypatch, ComboElement)


@pytest.fixture
def plot_rects(monkeypatch: pytest.MonkeyPatch) -> dict[str, _Rect]:
    return _record_rects(monkeypatch, PlotElement)


def _skill_example() -> dict[str, Any]:
    """Return the keyword arguments of the dashboard skill's ``scene_show`` example."""
    fence = re.search(r"```python\n(.*?)```", _SKILL.read_text(), re.DOTALL)
    assert fence is not None
    statement = ast.parse(fence.group(1)).body[0]
    assert isinstance(statement, ast.Expr)
    call = statement.value
    assert isinstance(call, ast.Call)
    return {kw.arg: ast.literal_eval(kw.value) for kw in call.keywords if kw.arg}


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

    def test_dashboard_metric_cards_each_stay_inside_their_own_third(
        self, display: RealImguiPopups, text_rects: dict[str, _Rect]
    ) -> None:
        display.show_wire(_FRAME, _dashboard())
        display.frames(3)
        value = text_rects["alpha-value"]
        third = (value.window_right - value.window_left) / 3
        # Window padding trims a few pixels off each cell, so allow that slack.
        slack = 8.0
        cells = [
            (
                value.window_left + k * third - slack,
                value.window_left + (k + 1) * third + slack,
            )
            for k in range(len(_CARDS))
        ]
        inside = [
            lo <= text_rects[f"{name}-value"].left
            and text_rects[f"{name}-value"].right <= hi
            for name, (lo, hi) in zip(_CARDS, cells, strict=True)
        ]
        assert inside == [True, True, True]

    def test_a_voice_picker_beside_an_icon_button_keeps_the_combo_wide(
        self, display: RealImguiPopups, combo_rects: dict[str, _Rect]
    ) -> None:
        voice = {
            "kind": "combo",
            "id": "voice",
            "label": "",
            "items": ["Aria (en-US, neural, conversational, warm)"],
            "selected": 0,
        }
        preview = {"kind": "button", "id": "preview", "label": "\u25b6"}
        display.show_wire(_FRAME, _columns(voice, preview), size=(340, 200))
        display.frames(3)
        picker = combo_rects["voice"]
        assert picker.right - picker.left >= 250.0

    def test_skill_example_shows_every_row_of_its_table(
        self, display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        painted: set[int] = set()
        visible = TableRowPainter._visible_indices

        def spy(count: int, *, ensure: int = -1) -> Iterator[int]:
            for index in visible(count, ensure=ensure):
                painted.add(index)
                yield index

        monkeypatch.setattr(TableRowPainter, "_visible_indices", staticmethod(spy))
        call = _skill_example()
        display.show_wire(
            _FRAME,
            *call["elements"],
            size=tuple(call["frame_size"]),
        )
        display.frames(2)
        painted.clear()
        display.frames(1)
        assert painted == {0, 1, 2, 3, 4}

    def test_empty_columns_group_opens_no_table_and_leaves_its_sibling_painted(
        self,
        display: RealImguiPopups,
        rects: dict[str, _Rect],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        tables: list[str] = []
        begin_table = imgui.begin_table

        def spy(name: str, columns: int, flags: int, size: imgui.ImVec2) -> bool:
            tables.append(name)
            return begin_table(name, columns, flags, size)

        monkeypatch.setattr(imgui, "begin_table", spy)
        display.show_wire(_FRAME, _columns(), _input("after"))
        display.frames(3)
        assert (tables, "after" in rects) == ([], True)

    def test_columns_group_in_an_auto_resize_frame_keeps_both_children_visible(
        self, display: RealImguiPopups, rects: dict[str, _Rect]
    ) -> None:
        display.show_wire(
            _FRAME, _columns(_input("a"), _input("b")), flags={"auto_resize": True}
        )
        display.frames(6)
        settled = rects["b"]
        display.frames(6)
        later = rects["b"]
        assert (
            settled.window_right - settled.window_left
            == later.window_right - later.window_left
            and later.right <= later.window_right
            and later.right - later.left > 0
        )

    def test_nested_columns_groups_keep_every_leaf_inside_the_window(
        self, display: RealImguiPopups, rects: dict[str, _Rect]
    ) -> None:
        inner = _columns(_input("c"), _input("d")) | {"id": "inner"}
        display.show_wire(_FRAME, _columns(_input("a"), inner))
        display.frames(3)
        assert {k: r.right <= r.window_right for k, r in rects.items()} == {
            "a": True,
            "c": True,
            "d": True,
        }

    def test_child_that_raises_leaves_no_group_or_table_open(
        self, display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(elem: TextElement) -> None:
            msg = f"cannot paint {elem.id}"
            raise RuntimeError(msg)

        monkeypatch.setattr(TextElement, "render", boom)
        group = cast(
            "Element",
            agent_element_factory().element_from_dict(
                _columns({"kind": "text", "id": "t", "content": "x"})
            ),
        )
        with pytest.raises(RuntimeError, match="cannot paint t"):
            display.render_bare(group)

    def test_begin_table_failure_leaves_no_group_open(
        self, display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(name: str, columns: int, flags: int = 0, *_: object) -> bool:
            msg = f"cannot open {name}"
            raise RuntimeError(msg)

        monkeypatch.setattr(imgui, "begin_table", refuse)
        group = GroupElement(
            id="g", layout="columns", children=[TextElement(id="t", content="x")]
        )
        with pytest.raises(RuntimeError, match="cannot open"):
            display.render_bare(group)

    def test_more_children_than_a_row_holds_paint_as_successive_rows(
        self,
        display: RealImguiPopups,
        text_rects: dict[str, _Rect],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        columns: list[int] = []
        begin_table = imgui.begin_table

        def spy(name: str, count: int, flags: int, size: imgui.ImVec2) -> bool:
            columns.append(count)
            return begin_table(name, count, flags, size)

        monkeypatch.setattr(imgui, "begin_table", spy)
        count = 2 * GroupElement.COLUMN_LIMIT + 5
        wide = GroupElement(
            id="wide",
            layout="columns",
            children=[TextElement(id=f"t{n}", content="x") for n in range(count)],
        )
        display.render_bare(wide)
        assert (columns, len(text_rects)) == ([32, 32, 5], count)


_DRAWING = {
    "kind": "draw",
    "id": "result",
    "width": 120,
    "height": 36,
    "commands": [{"cmd": "text", "pos": [1, 9], "text": "YOUR TURN"}],
}


class TestColumnsInAFittingWindow:
    @pytest.mark.parametrize("scale", [1.0, 14 / 11.5])
    @pytest.mark.parametrize(
        ("kind", "child", "count"),
        [
            (
                ButtonElement,
                {"kind": "button", "label": "Level: Hard", "width": 104},
                2,
            ),
            (ButtonElement, {"kind": "button", "label": "Deploy to production"}, 2),
            (
                ButtonElement,
                {"kind": "button", "label": "Refresh now", "small": True},
                5,
            ),
            (ButtonElement, {"kind": "button", "label": "Back", "arrow": "left"}, 20),
            (CheckboxElement, {"kind": "checkbox", "label": "Show the move list"}, 2),
            (CheckboxElement, {"kind": "checkbox", "label": ""}, 20),
            (
                DrawElement,
                {"kind": "draw", "width": 372, "height": 36, "commands": []},
                1,
            ),
        ],
    )
    def test_every_child_is_painted_whole(
        self,
        display: RealImguiPopups,
        monkeypatch: pytest.MonkeyPatch,
        kind: type[Element],
        child: Mapping[str, object],
        count: int,
        scale: float,
    ) -> None:
        cut: dict[str, float] = {}
        paint = kind.render

        def record(elem: Element) -> None:
            paint(elem)
            edge = imgui.get_window_draw_list().get_clip_rect_max().x
            cut[elem.id] = imgui.get_item_rect_max().x - edge

        monkeypatch.setattr(kind, "render", record)
        display.font_scale(scale)
        children = ({**child, "id": name} for name in "abcdefghijklmnopqrst"[:count])
        row = _columns(_DRAWING, *children)
        display.show_wire(_FRAME, row, flags={"auto_resize": True})
        display.frames(8)
        assert {k: v for k, v in cut.items() if v > 0.5} == {}

    @pytest.mark.parametrize("scale", [1.0, 14 / 11.5])
    def test_a_nested_row_too_wide_for_the_screen_leaves_its_neighbour_readable(
        self,
        display: RealImguiPopups,
        monkeypatch: pytest.MonkeyPatch,
        scale: float,
    ) -> None:
        rooms: list[float] = []
        paint = DrawElement.render

        def record(elem: DrawElement) -> None:
            rooms.append(imgui.get_content_region_avail().x)
            paint(elem)

        monkeypatch.setattr(DrawElement, "render", record)
        display.font_scale(scale)
        table = {
            "kind": "table",
            "id": "log",
            "columns": ["Request", "Reply"],
            "rows": [["x" * 90, "y" * 90]],
        }
        refresh = {"kind": "button", "id": "refresh", "label": "Refresh"}
        nested = _columns(table, refresh) | {"id": "nested"}
        drawing = _DRAWING | {"width": 300}
        display.show_wire(_FRAME, _columns(nested, drawing))
        display.frames(8)

        assert rooms[-1] >= 300.0 * scale - 1.0
