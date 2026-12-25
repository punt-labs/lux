"""Content that fills a tile ends inside it: the tile has nothing to scroll."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    imgui.get_io().fonts.add_font_default_vector()
    yield popups
    popups.destroy()


@pytest.mark.parametrize("scale", [1.0, 1.25])
def test_a_tile_whose_content_fills_it_does_not_scroll(
    display: RealImguiPopups, scale: float
) -> None:
    log: dict[str, object] = {
        "kind": "log",
        "id": "build",
        "lines": [{"text": f"step {i}", "level": "info"} for i in range(80)],
    }
    imgui.get_style().font_scale_dpi = scale  # the desktop's scale
    display.show_wire("log", log)
    display.frames(10)

    assert display.frame_window("log").scroll_max.y == 0.0
