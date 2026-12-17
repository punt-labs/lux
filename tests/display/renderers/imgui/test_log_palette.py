"""LogPalette — the text colour of each log level."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.log_palette import LogPalette
from punt_lux.wire.model.elements.log_line import LogLevel, LogLine


@pytest.fixture(autouse=True)
def _context() -> Iterator[None]:
    imgui.create_context()
    yield
    imgui.destroy_context()


def _rgba(level: LogLevel) -> tuple[float, float, float, float]:
    color = LogPalette.color(level)
    return (color.x, color.y, color.z, color.w)


@pytest.mark.parametrize("level", LogLine.LEVELS)
def test_every_level_has_an_opaque_colour(level: LogLevel) -> None:
    assert _rgba(level)[3] == 1.0


def test_error_is_red_dominant() -> None:
    red, green, blue, _ = _rgba("error")
    assert red > green and red > blue


def test_the_four_levels_are_four_colours() -> None:
    assert len({_rgba(level) for level in LogLine.LEVELS}) == 4


def test_info_is_the_themes_text_colour() -> None:
    theme = imgui.get_style_color_vec4(imgui.Col_.text)
    assert _rgba("info") == (theme.x, theme.y, theme.z, theme.w)
