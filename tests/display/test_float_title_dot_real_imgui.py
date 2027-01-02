"""The dot on a floating window's title stands clear of the border."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.look_dot import LookDot
from punt_lux.display.theme.worn_palette import WornPalette
from tests.display.real_imgui_popups import RealImguiPopups


@pytest.fixture
def ui(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    display = RealImguiPopups(monkeypatch)
    yield display
    display.destroy()


def test_the_dot_has_the_same_left_space_as_a_title_without_one(
    ui: RealImguiPopups, monkeypatch: pytest.MonkeyPatch
) -> None:
    centres: list[float] = []

    def record(*args: float) -> None:
        centres.append(args[2])

    monkeypatch.setattr(LookDot, "paint", record)
    imgui.new_frame()
    imgui.set_next_window_pos((100.0, 100.0))
    imgui.begin("floating")
    FloatBorder(imgui, WornPalette.current(), is_selected=False).paint_dot()
    imgui.end()
    imgui.end_frame()

    assert centres == [100.0 + FloatBorder.title_pad() + LookDot.radius()]
