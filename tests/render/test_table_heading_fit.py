"""A fitted window holds its width around aligned headings; the header menu.

Real ImGui: a window that wraps its content, with Lux's own paddings, stepped
for a minute's worth of layout passes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.auto_fit_window import AutoFitWindow
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.table import ImGuiTableRenderer
from punt_lux.display.renderers.imgui.table_column_sync import TableColumnSync
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.elements.table_flags import TableFlags
from punt_lux.wire.model.elements.table_style import Align, TableStyle

if TYPE_CHECKING:
    from collections.abc import Iterator

_AUTO_RESIZE = int(imgui.WindowFlags_.always_auto_resize.value)


@pytest.fixture
def fitted(monkeypatch: pytest.MonkeyPatch) -> Iterator[imgui.IO]:
    """Yield the IO of a context that paints as a content-fitted Lux window."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1600.0, 900.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    imgui.get_style().cell_padding = imgui.ImVec2(6.0, 6.0)
    imgui.get_style().frame_padding = imgui.ImVec2(5.0, 2.0)
    monkeypatch.setattr(AutoFitWindow, "is_painting", staticmethod(lambda: True))
    yield io
    imgui.destroy_context()


def _renderer(
    align: Align,
    flags: list[str],
    *,
    mode: str = "none",
    cell: str = "8",
    name: str = "t",
) -> ImGuiTableRenderer:
    elem = TableElement(
        id=name,
        columns=("Task", "Time taken"),
        rows=(("A", cell), ("B", "12")),
        style=TableStyle(column_align=(align, align)),
        flags=TableFlags.from_wire(flags),
        selection_mode="single" if mode == "single" else "none",
    )
    factory = MagicMock()
    factory.widget_state = WidgetState(TableStates())
    return ImGuiTableRenderer(elem, cast("ImGuiRendererFactory", factory))


def _widths(
    renderer: ImGuiTableRenderer, window: str = "w", frames: int = 60
) -> list[float]:
    """Return the window's width on each of ``frames`` frames."""
    widths: list[float] = []
    for _ in range(frames):
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0))
        imgui.begin(window, None, _AUTO_RESIZE)
        renderer.paint()
        widths.append(imgui.get_window_width())
        imgui.end()
        imgui.render()
    return widths


def _settled(align: Align, flags: list[str], mode: str, cell: str) -> float:
    """Return the width a new window holds, the same at frames 10 and 60."""
    renderer = _renderer(align, flags, mode=mode, cell=cell, name=align)
    widths = _widths(renderer, window=align)
    assert widths[9] == widths[59]
    return widths[59]


@pytest.mark.parametrize("flags", [["sortable"], ["sortable", "resizable"]])
@pytest.mark.parametrize("mode", ["none", "single"])
@pytest.mark.parametrize("align", ["right", "center"])
class TestAFittedWindowHoldsItsWidth:
    def test_headings_wider_than_cells_need_no_more_than_left_aligned(
        self, fitted: imgui.IO, align: Align, mode: str, flags: list[str]
    ) -> None:
        left = _settled("left", flags, mode, "8")
        assert _settled(align, flags, mode, "8") <= left + 1.0

    def test_cells_wider_than_headings_add_at_most_the_arrow(
        self, fitted: imgui.IO, align: Align, mode: str, flags: list[str]
    ) -> None:
        cell = "a value much wider than its heading"
        left = _settled("left", flags, mode, cell)
        arrow = float(int(imgui.get_font_size() * 0.65 + 5.0))
        # One arrow's room in each of the two columns.
        assert _settled(align, flags, mode, cell) <= left + 2.0 * arrow


@pytest.mark.parametrize(
    ("below", "opened"), [(6.0, True), (40.0, False)], ids=["header", "body"]
)
def test_a_right_click_past_the_last_column(
    fitted: imgui.IO,
    monkeypatch: pytest.MonkeyPatch,
    below: float,
    opened: bool,
) -> None:
    """The header row opens the table's own menu there; the body opens none."""

    def wide(elem: TableElement, sync: TableColumnSync) -> float:
        return 400.0

    monkeypatch.setattr(ImGuiTableRenderer, "_outer_width", staticmethod(wide))
    renderer = _renderer("left", ["resizable", "sortable"])
    mouse = (-1.0, -1.0)
    seen: list[tuple[bool, int]] = []
    for index in range(16):
        fitted.add_mouse_pos_event(*mouse)
        if index in (10, 12):
            fitted.add_mouse_button_event(1, index == 10)
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0))
        imgui.begin("w", None, _AUTO_RESIZE)
        top = imgui.get_cursor_screen_pos()
        renderer.paint()
        table = imgui.internal.table_find_by_id(imgui.get_id("##table_t"))
        seen.append((table.is_context_popup_open, table.context_popup_column))
        mouse = (top.x + 380.0, top.y + below)
        imgui.end()
        imgui.render()
    is_open, column = seen[-1]
    assert is_open is opened
    if opened:
        assert column == -1
