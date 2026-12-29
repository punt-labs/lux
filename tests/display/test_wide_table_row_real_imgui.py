"""A row of a wide table and its neighbours stays inside a fitting window.

Real ImGui and the production ``RenderLoop``: what is read back is the window
and the room each neighbour of the table was given.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui, implot

from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.group import GroupElement
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from punt_lux.wire.model.element_abc import Element

_FRAME = "float"
_LINES = 16.0  # the least a column holding text is given


def _table(chars: int) -> dict[str, object]:
    return {
        "kind": "table",
        "id": "log",
        "columns": ["Request", "Reply"],
        "rows": [["x" * chars, "y" * chars]],
    }


_GROUP: dict[str, object] = {
    "kind": "group",
    "id": "side",
    "layout": "rows",
    "children": [
        {"kind": "text", "id": "head", "content": "Release 4.2", "style": "heading"},
        {"kind": "text", "id": "body", "content": "Two checks are waiting."},
        {"kind": "button", "id": "approve", "label": "Approve"},
    ],
}
_DRAWING: dict[str, object] = {
    "kind": "draw",
    "id": "map",
    "width": 300,
    "height": 120,
    "commands": [],
}
_ORDERS = {
    "table-first": (_table(90), _GROUP),
    "group-first": (_GROUP, _table(90)),
    "drawing-first": (_DRAWING, _table(90), _GROUP),
    "drawing-last": (_GROUP, _table(90), _DRAWING),
}


def _columns(*children: Mapping[str, object]) -> dict[str, object]:
    return {
        "kind": "group",
        "id": "row",
        "layout": "columns",
        "children": list(children),
    }


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    imgui.get_io().display_size = imgui.ImVec2(1280.0, 800.0)
    popups.untile()
    implot.create_context()
    yield popups
    implot.destroy_context()
    popups.destroy()


@pytest.fixture
def side(monkeypatch: pytest.MonkeyPatch) -> dict[str, tuple[float, float]]:
    """Record the room the side group and its button were last painted in."""
    seen: dict[str, tuple[float, float]] = {}

    def watch(kind: type[Element]) -> None:
        paint = kind.render

        def record(elem: Element) -> None:
            room = imgui.get_content_region_avail().x
            paint(elem)
            edge = imgui.get_window_pos().x + imgui.get_window_size().x
            # The group's column must end inside the window's padding, too.
            right = imgui.get_item_rect_min().x + room
            if elem.id == "approve":
                right = imgui.get_item_rect_max().x
            if elem.id in ("side", "approve"):
                padding = imgui.get_style().window_padding.x
                seen[elem.id] = (room, right - edge + padding)

        monkeypatch.setattr(kind, "render", record)

    watch(GroupElement)
    watch(ButtonElement)
    return seen


@pytest.mark.parametrize("scale", [1.0, 14 / 11.5])
@pytest.mark.parametrize("order", _ORDERS)
def test_a_wide_table_pushes_no_neighbour_past_the_window(
    display: RealImguiPopups,
    side: dict[str, tuple[float, float]],
    order: str,
    scale: float,
) -> None:
    display.font_scale(scale)
    scene = _columns(*_ORDERS[order])
    display.show_wire(_FRAME, scene, flags={"auto_resize": True})
    display.frames(3)
    window = display.frame_window(_FRAME)
    early = (window.size.x, window.size.y)
    display.frames(6)
    line = 13.0 * scale

    assert window.size.x <= 1280.0
    assert side["approve"][1] <= 0.0
    assert side["side"][1] <= 1.0
    assert side["side"][0] >= _LINES * line - 1.0
    assert (window.size.x, window.size.y) == early


@pytest.mark.parametrize("scale", [1.0, 14 / 11.5])
def test_a_drawing_leaves_a_neighbour_its_floor_when_the_room_holds_it(
    display: RealImguiPopups, side: dict[str, tuple[float, float]], scale: float
) -> None:
    display.font_scale(scale)
    display.show_wire(_FRAME, _columns(_DRAWING, _table(90), _GROUP), size=(1000, 300))
    display.frames(8)

    assert side["side"][0] >= _LINES * 13.0 * scale - 1.0


_NESTED = _columns(_table(90), _DRAWING) | {"id": "inner"}
# More children than one table row holds, the wide one opening the second row.
_FILLERS = [
    {"kind": "button", "id": f"b{n}", "label": ""}
    for n in range(GroupElement.COLUMN_LIMIT)
]


@pytest.mark.parametrize(
    "children",
    [(_NESTED, _GROUP), (*_FILLERS, _table(90), _GROUP)],
    ids=["nested", "second-row"],
)
def test_a_wide_table_below_the_top_row_stays_inside_the_window(
    display: RealImguiPopups,
    side: dict[str, tuple[float, float]],
    children: tuple[Mapping[str, object], ...],
) -> None:
    display.show_wire(_FRAME, _columns(*children), flags={"auto_resize": True})
    display.frames(8)
    window = display.frame_window(_FRAME)
    settled = (window.size.x, window.size.y)
    display.frames(4)

    assert window.size.x <= 1280.0
    assert side["approve"][1] <= 0.0
    assert (window.size.x, window.size.y) == settled


@pytest.fixture
def cut(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """Record how far each button ran past the column it is in."""
    seen: dict[str, float] = {}
    paint = ButtonElement.render

    def record(elem: ButtonElement) -> None:
        paint(elem)
        edge = imgui.get_window_draw_list().get_clip_rect_max().x
        seen[str(elem.id)] = imgui.get_item_rect_max().x - edge

    monkeypatch.setattr(ButtonElement, "render", record)
    return seen


def test_a_wide_table_leaves_room_for_the_scrollbar_of_its_window(
    display: RealImguiPopups,
) -> None:
    tall = _DRAWING | {"height": 1200}
    scene = _columns(tall, _table(90), _GROUP)
    display.show_wire(_FRAME, scene, flags={"auto_resize": True})
    display.frames(8)
    window = display.frame_window(_FRAME)

    assert window.scrollbar_y
    assert window.scroll_max.x == 0.0  # nothing to slide sideways


@pytest.mark.parametrize("flags", [{}, {"auto_resize": True}])
def test_a_row_inside_a_column_keeps_to_that_column(
    display: RealImguiPopups, cut: dict[str, float], flags: dict[str, bool]
) -> None:
    inner = _columns(_table(90), _GROUP) | {"id": "inner"}
    display.show_wire(_FRAME, _columns(inner, _DRAWING), flags=flags)
    display.frames(8)

    assert cut["approve"] <= 0.0
