"""Bars, spacing and borders grow with the desktop scale and the font size."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.dock_bar import DockBar
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.scale import Scale
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator


@dataclass(frozen=True, slots=True)
class _Factors:
    font_scale_dpi: float
    font_scale_main: float


@pytest.fixture(autouse=True)
def _unscaled() -> Iterator[None]:
    Scale.follow(_Factors(1.0, 1.0))
    yield
    Scale.follow(_Factors(1.0, 1.0))


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    # Named, so ImGui does not choose another default when the size changes.
    imgui.get_io().fonts.add_font_default_vector()
    yield popups
    popups.destroy()


@pytest.mark.parametrize(
    ("desktop", "font", "bar", "border"),
    [(1.0, 1.0, 30, 2), (1.25, 1.0, 38, 3), (1.0, 1.2, 36, 2), (1.25, 1.2, 45, 3)],
)
def test_both_bars_and_the_border_follow_both_factors(
    display: RealImguiPopups, desktop: float, font: float, bar: int, border: int
) -> None:
    imgui.get_style().font_scale_dpi = desktop
    display.font_scale(font)
    display.wear(LuxTheme.offered()[0].name)

    display.frames(3)

    assert imgui.get_main_viewport().work_pos.y == bar  # the menu bar
    assert DockBar.height() == bar
    assert Scale.px(LuxTheme.TILE_BORDER) == border
    assert imgui.get_style().scrollbar_size == Scale.px(14.0)


def test_a_size_is_whole_pixels_and_zero_stays_zero() -> None:
    Scale.follow(_Factors(1.25, 1.0))

    assert (Scale.px(1.0), Scale.px(10.0), Scale.px(0.0)) == (1.0, 13.0, 0.0)
    assert Scale.pair(5.0, 2.0) == (6.0, 3.0)
