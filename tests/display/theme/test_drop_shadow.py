"""The shadow lies outside its window and shows more below than above."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from punt_lux.display.theme.drop_shadow import DropShadow
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.worn_palette import WornPalette


class _Imgui:
    """A 200x100 window at (50, 50) that records each shadow rect."""

    def __init__(self) -> None:
        self._band = (0.0, 0.0, 0.0, 0.0)
        self.pieces: list[tuple[float, float, float, float]] = []
        self.faint = 0.0
        self.colours: set[int] = set()

    @staticmethod
    def ImVec2(x: float, y: float) -> Any:  # noqa: N802 - ImGui's name
        return SimpleNamespace(x=x, y=y)

    def get_window_pos(self) -> Any:
        return self.ImVec2(50.0, 50.0)

    def get_window_size(self) -> Any:
        return self.ImVec2(200.0, 100.0)

    def get_color_u32(self, colour: tuple[float, ...]) -> int:
        self.faint = colour[3]
        return 7

    def get_window_draw_list(self) -> _Imgui:
        return self

    def push_clip_rect(
        self, low: Any, high: Any, *, intersect_with_current_clip_rect: bool
    ) -> None:
        self._band = (low.x, low.y, high.x, high.y)

    def pop_clip_rect(self) -> None: ...

    def add_rect_filled(
        self, low: Any, high: Any, colour: int, _rounding: float
    ) -> None:
        """Record what of the rect shows through the band in force."""
        self.colours.add(colour)
        x0, y0, x1, y1 = self._band
        left, top = max(low.x, x0), max(low.y, y0)
        right, bottom = min(high.x, x1), min(high.y, y1)
        if left < right and top < bottom:
            self.pieces.append((left, top, right, bottom))


def _painted() -> list[tuple[float, float, float, float]]:
    imgui = _Imgui()
    DropShadow(imgui).paint()
    return imgui.pieces


def test_nothing_is_painted_over_the_window() -> None:
    for left, top, right, bottom in _painted():
        assert right <= 50.0 or left >= 250.0 or bottom <= 50.0 or top >= 150.0


def test_the_shadow_reaches_further_below_than_above() -> None:
    pieces = _painted()

    above = 50.0 - min(piece[1] for piece in pieces)
    below = max(piece[3] for piece in pieces) - 150.0

    assert below > above > 0.0


@pytest.mark.parametrize(
    ("theme", "alpha"), [(LuxTheme.light(), 0.18), (LuxTheme.dark(), 0.6)]
)
def test_the_stacked_rects_add_up_to_the_mockups_black(
    theme: LuxTheme, alpha: float
) -> None:
    imgui = _Imgui()
    WornPalette.wear(theme.palette)
    try:
        DropShadow(imgui).paint()
    finally:
        WornPalette.wear(LuxTheme.dark().palette)

    assert theme.palette.shadow.alpha == alpha
    assert 1.0 - (1.0 - imgui.faint) ** 12 == pytest.approx(alpha)


def test_the_shape_is_the_mockups_offset_and_blur() -> None:
    pieces = _painted()

    # 0 8px 28px: the soft edge is 28 wide, centred on the window moved 8 down.
    assert min(piece[0] for piece in pieces) == 50.0 - 14.0
    assert max(piece[3] for piece in pieces) == 150.0 + 8.0 + 14.0


def test_every_rect_is_painted_in_the_shade() -> None:
    imgui = _Imgui()

    DropShadow(imgui).paint()

    assert imgui.colours == {7}


def test_a_modal_casts_the_mockups_deeper_shadow() -> None:
    imgui = _Imgui()

    DropShadow.for_modal(imgui).paint()

    # 0 12px 40px: a 40 wide soft edge, centred on the window moved 12 down.
    assert min(piece[0] for piece in imgui.pieces) == 50.0 - 20.0
    assert max(piece[3] for piece in imgui.pieces) == 150.0 + 12.0 + 20.0
