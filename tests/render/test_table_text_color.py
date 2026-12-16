"""RgbaText.from_hex — a hex string becomes a text colour, else the theme's."""

from __future__ import annotations

import pytest

from punt_lux.display.renderers.imgui.table_text_color import RgbaText, ThemeText


def test_empty_is_the_theme_text() -> None:
    assert RgbaText.from_hex("") == ThemeText()


def test_unreadable_hex_is_rejected() -> None:
    with pytest.raises(ValueError, match="nothex"):
        RgbaText.from_hex("#nothex")


@pytest.mark.parametrize(
    ("hex_color", "rgba"),
    [
        ("#FF0000", (1.0, 0.0, 0.0, 1.0)),
        ("#FF000000", (1.0, 0.0, 0.0, 0.0)),
    ],
)
def test_readable_is_an_rgba_text(
    hex_color: str, rgba: tuple[float, float, float, float]
) -> None:
    assert RgbaText.from_hex(hex_color) == RgbaText(rgba)
