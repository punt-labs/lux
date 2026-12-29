"""A floating frame opens wide enough for a table that shares a columns group.

Real ImGui and the production ``RenderLoop``: what is read back is the room
each painted cell was given against the width of its text.
"""

from __future__ import annotations

from contextlib import AbstractContextManager, contextmanager
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui, implot

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.renderers.imgui.draw import ImGuiDrawRenderer
from punt_lux.display.renderers.imgui.table_cell_painter import CellPainter
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator, Mapping

_FRAME = "float"
_ROWS = [
    ["api-gateway", "eu-west-1", "healthy", "42 ms"],
    ["billing-worker", "us-east-2", "degraded", "310 ms"],
    ["mail-relay", "ap-south-1", "down", "timeout"],
]
_DRAWING: dict[str, object] = {
    "kind": "draw",
    "id": "map",
    "width": 300,
    "height": 220,
    "commands": [],
}
_TEXT: dict[str, object] = {
    "kind": "text",
    "id": "note",
    "content": "Mail relay has been unreachable since the certificate rotation.",
}


def _table(ident: str) -> dict[str, object]:
    return {
        "kind": "table",
        "id": ident,
        "columns": ["Service", "Region", "Status", "p95 latency"],
        "rows": _ROWS,
    }


def _group(
    layout: str, ident: str, *children: Mapping[str, object]
) -> dict[str, object]:
    return {"kind": "group", "id": ident, "layout": layout, "children": list(children)}


# Capitals are wider than the same count of lower-case letters.
_CAPITALS: dict[str, object] = _table("t") | {
    "rows": [
        *_ROWS,
        ["MAMMOTH-WORKS", "us-east-2", "DEGRADED", "310 ms"],
        ["MOHAMMED OWEN", "eu-west-1", "WARMING", "42 ms"],
    ]
}

_SCENES = {
    "capitals-beside-drawing": _group("columns", "row", _CAPITALS, _DRAWING),
    "beside-drawing": _group("columns", "row", _table("t"), _DRAWING),
    "beside-text": _group("columns", "row", _table("t"), _TEXT),
    "two-tables": _group("columns", "row", _table("a"), _table("b")),
    "under-text-beside-drawing": _group(
        "columns", "row", _group("rows", "stack", _TEXT, _table("t")), _DRAWING
    ),
}


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    imgui.get_io().display_size = imgui.ImVec2(1280.0, 800.0)  # the Lux screen
    popups.untile()
    implot.create_context()
    FontLoader.clear()  # an earlier context's faces went with its atlas
    FontLoader.wear(InterfaceFace.named("inter"))  # proportional, as shipped
    yield popups
    FontLoader.clear()
    implot.destroy_context()
    popups.destroy()


@pytest.fixture
def cut(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """Record, for each cell text last painted, how far it overran its column."""
    seen: dict[str, float] = {}
    styled = CellPainter.styled

    @contextmanager
    def spy(self: CellPainter, row_id: str, column: int, text: str) -> Generator[None]:
        inner: AbstractContextManager[None] = styled(self, row_id, column, text)
        with inner:
            room = imgui.get_content_region_avail().x
            seen[text] = imgui.calc_text_size(text).x - room
            yield

    monkeypatch.setattr(CellPainter, "styled", spy)
    return seen


@pytest.mark.parametrize("points", [10.5, 11.5, 14.0])
@pytest.mark.parametrize("scene", _SCENES)
def test_a_floating_frame_shows_every_table_cell_whole(
    display: RealImguiPopups, cut: dict[str, float], scene: str, points: float
) -> None:
    display.font_scale(points / 13.0)
    display.show_wire(_FRAME, _SCENES[scene])
    display.frames(6)
    assert cut, "no table cell was painted"
    assert {text: over for text, over in cut.items() if over > 0.0} == {}


@pytest.mark.parametrize("points", [10.5, 14.0])
def test_a_table_wider_than_the_screen_leaves_the_drawing_beside_it_whole(
    display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch, points: float
) -> None:
    rooms: list[float] = []
    begin = ImGuiDrawRenderer.begin

    def spy(self: ImGuiDrawRenderer) -> bool:
        rooms.append(imgui.get_content_region_avail().x)
        return begin(self)

    monkeypatch.setattr(ImGuiDrawRenderer, "begin", spy)
    wide = _table("t") | {"rows": [["x" * 90, "y" * 90, "z", "w"]]}
    display.font_scale(points / 13.0)
    display.show_wire(_FRAME, _group("columns", "row", wide, _DRAWING))
    display.frames(6)
    painted = 300.0 * points / 13.0 - 1.0  # a drawing scales with the interface
    assert display.frame_window(_FRAME).size.x <= 1280.0 and rooms[-1] >= painted


def test_a_window_ten_pixels_narrower_cuts_a_row_by_about_as_much(
    display: RealImguiPopups, cut: dict[str, float]
) -> None:
    display.font_scale(11.5 / 13.0)
    display.show_wire(_FRAME, _SCENES["beside-text"])
    display.frames(6)
    window = display.frame_window(_FRAME)
    narrower = imgui.ImVec2(window.size.x - 10.0, window.size.y)
    imgui.internal.set_window_size(window, narrower)
    cut.clear()
    display.frames(3)

    assert sum(over for over in cut.values() if over > 0.0) <= 12.0
