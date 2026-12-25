"""A log in a tile takes the tile's width, so nothing runs under the scrollbar."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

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
