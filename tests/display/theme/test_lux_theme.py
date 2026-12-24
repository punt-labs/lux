"""LuxTheme: the minimal look's values, with no ImGui import."""

from __future__ import annotations

import ast
from pathlib import Path

from punt_lux.display.theme import lux_theme
from punt_lux.display.theme.lux_theme import LuxTheme, Rgba


def test_minimal_theme_has_omarchys_border_and_gaps() -> None:
    theme = LuxTheme.black_is_black()
    assert (theme.border_size, theme.rounding) == (2.0, 0.0)
    assert (theme.gaps.inner, theme.gaps.outer) == (5.0, 10.0)


def test_selected_border_is_bright_and_the_rest_dim() -> None:
    theme = LuxTheme.black_is_black()
    assert theme.border_for(is_selected=True) == Rgba(0.2, 0.8, 1.0, 0.93)
    assert theme.border_for(is_selected=False).alpha < 0.7
    assert theme.border_for(is_selected=True) != theme.border_for(is_selected=False)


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
