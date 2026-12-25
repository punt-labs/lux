"""Changing the theme changes colours: every style size stays as it was."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from imgui_bundle import imgui

from punt_lux.display.theme.scale import Scale
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

_PAIRS = ("window_padding", "frame_padding", "item_spacing", "cell_padding")
_SIZES = ("scrollbar_size", "grab_min_size", "indent_spacing", "window_border_size")


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    yield popups
    popups.destroy()
    # The scale is held for the process: put it back for the next test.
    imgui.create_context()
    Scale.follow(imgui.get_style())
    imgui.destroy_context()


def _sizes() -> Mapping[str, object]:
    style: Any = imgui.get_style()  # its sizes are read by name
    pairs = {n: (getattr(style, n).x, getattr(style, n).y) for n in _PAIRS}
    return pairs | {n: getattr(style, n) for n in _SIZES}


def test_sizes_are_the_same_at_startup_and_after_each_theme(
    display: RealImguiPopups,
) -> None:
    imgui.get_style().font_scale_dpi = 1.25
    display.wear("dark")
    display.frames(2)
    # What HelloImGui does once at startup, after the style has been written.
    imgui.get_style().scale_all_sizes(1.25)
    display.frames(2)
    startup = _sizes()

    display.wear("light")
    display.frames(2)
    in_light = _sizes()
    display.wear("dark")
    display.frames(2)

    assert startup == in_light == _sizes()
    assert startup["cell_padding"] == (8.0, 8.0)  # 6 at scale 1, scaled once
