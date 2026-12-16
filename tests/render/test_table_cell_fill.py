"""RgbaFill.from_hex — a hex string becomes a cell fill, else the table's."""

from __future__ import annotations

import pytest

from punt_lux.display.renderers.imgui.table_cell_fill import RgbaFill, ThemeFill


def test_empty_is_the_theme_fill() -> None:
    assert RgbaFill.from_hex("") == ThemeFill()


def test_unreadable_hex_is_rejected() -> None:
    with pytest.raises(ValueError, match="nothex"):
        RgbaFill.from_hex("#nothex")


@pytest.mark.parametrize(
    ("hex_color", "rgba"),
    [
        ("#00FF00", (0.0, 1.0, 0.0, 1.0)),
        ("#00FF0000", (0.0, 1.0, 0.0, 0.0)),
    ],
)
def test_readable_is_an_rgba_fill(
    hex_color: str, rgba: tuple[float, float, float, float]
) -> None:
    assert RgbaFill.from_hex(hex_color) == RgbaFill(rgba)
