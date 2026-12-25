"""LuxTheme: the minimal look's values, with no ImGui import."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from punt_lux.display.theme import lux_theme
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.palette import Palette, Rgba


def test_both_themes_share_every_size_and_differ_in_colour() -> None:
    dark, light = LuxTheme.offered()
    assert dark.gaps == light.gaps
    assert (dark.gaps.side, dark.gaps.stacked, dark.gaps.edge, dark.gaps.top) == (
        8.0,
        13.0,
        10.0,
        15.0,
    )
    assert (dark.TILE_BORDER, dark.FRAME_BORDER, dark.BAR_HEIGHT) == (2.0, 1.0, 30.0)
    assert dark.palette != light.palette


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_the_selected_border_is_ink(theme: LuxTheme) -> None:
    assert theme.border_for(is_selected=True) == theme.palette.ink
    assert theme.border_for(is_selected=False) == theme.palette.border


def test_the_dark_palette_is_the_designed_one() -> None:
    palette = Palette.dark()
    assert palette.desktop == Rgba.of(0x0D0D0D)
    assert palette.ink.bytes == (0xF2, 0xF2, 0xF2)


def test_rgba_reads_in_imgui_order() -> None:
    assert Rgba(0.1, 0.2, 0.3, 0.4).as_tuple() == (0.1, 0.2, 0.3, 0.4)


def test_theme_module_imports_no_imgui() -> None:
    source = Path(lux_theme.__file__).read_text(encoding="utf-8")
    imported = [
        node.module if isinstance(node, ast.ImportFrom) else a.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Import | ast.ImportFrom)
        for a in (node.names if isinstance(node, ast.Import) else node.names[:1])
    ]
    assert not [m for m in imported if m and "imgui" in m]
