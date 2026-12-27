"""A log in a tile takes the tile's width, so nothing runs under the scrollbar."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    yield popups
    popups.destroy()


def test_a_log_in_a_narrow_tile_stays_inside_it(display: RealImguiPopups) -> None:
    log: dict[str, object] = {
        "kind": "log",
        "id": "build",
        "lines": [{"text": f"step {i}", "level": "info"} for i in range(40)],
    }
    display.show_wire("log", log)
    for name in ("one", "two", "three"):
        display.show_text(name)
    display.frames(10)

    window = display.frame_window("log")

    assert window.content_size.x <= window.inner_rect.max.x - window.inner_rect.min.x


def _log() -> dict[str, object]:
    lines = [{"text": f"step {i}", "level": "info"} for i in range(40)]
    return {"kind": "log", "id": "build", "lines": lines}


def _view_height(display: RealImguiPopups) -> float:
    display.frames(10)
    (view,) = [w for w in LiveContext().windows if "##log_build" in w.name]
    return view.size.y


def _rows(count: int) -> float:
    padding = 2 * imgui.get_style().window_padding.y
    return count * imgui.get_text_line_height_with_spacing() + padding


@pytest.mark.parametrize("tall", [340, 800], ids=["short", "tall"])
def test_a_log_ending_a_tile_leaves_the_scrolling_to_itself(
    display: RealImguiPopups, tall: int
) -> None:
    imgui.get_io().display_size = imgui.ImVec2(1000, tall)
    display.show_wire("log", _log())

    height = _view_height(display)

    window = display.frame_window("log")
    assert window.scroll_max.y == 0
    assert height > window.inner_rect.get_height() - 4 * imgui.get_frame_height()


def test_a_floating_log_keeps_its_natural_rows(display: RealImguiPopups) -> None:
    display.untile()
    display.show_wire("log", _log())

    assert _view_height(display) == pytest.approx(_rows(16), abs=1)


def test_a_log_with_no_room_left_in_its_tile_stays_readable(
    display: RealImguiPopups,
) -> None:
    above = [{"kind": "text", "id": f"t{i}", "content": "x"} for i in range(40)]
    display.show_wire("log", *above, _log())

    assert _view_height(display) == pytest.approx(_rows(16), abs=1)
