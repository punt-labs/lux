"""Linux fallback discovery merges existing fonts and tolerates absent assets."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from imgui_bundle import imgui

from punt_lux.display.terminal import font

_MENLO = "/System/Library/Fonts/Menlo.ttc"  # mono cover for U+276F prompt ornament
_ARIAL = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
_HIRAGINO = "/System/Library/Fonts/Hiragino Sans GB.ttc"


def test_menlo_precedes_proportional_arial_for_mono_ornaments() -> None:
    """Menlo supplies the monospace prompt ornament (U+276F) absent from the

    base fonts, and must merge before the proportional Arial Unicode so its
    fixed-width glyph wins the fallback race.
    """
    paths = [path for path, _color in font._FALLBACKS]
    assert _MENLO in paths, "Menlo fallback dropped; U+276F renders as tofu"
    assert paths.index(_MENLO) < paths.index(_ARIAL)


def test_menlo_precedes_the_cjk_face_for_cyrillic_and_greek() -> None:
    """Hiragino draws these a full em wide, which one cell shrinks to half size."""
    paths = [path for path, _color in font._FALLBACKS]
    assert paths.index(_MENLO) < paths.index(_HIRAGINO)


@pytest.mark.parametrize("fallbacks", [False, True])
def test_terminal_font_merges_only_existing_linux_fallbacks(fallbacks: bool) -> None:
    available = {str(font._MONO)}
    linux = {path for path, _color in font._FALLBACKS if path.startswith("/usr/")}
    assert linux
    if fallbacks:
        available.update(linux)
    atlas = Mock()

    def exists(path: Path) -> bool:
        return str(path) in available

    with (
        patch(
            "punt_lux.display.terminal.font.Path.exists",
            exists,
        ),
        patch(
            "punt_lux.display.terminal.font.imgui.get_io",
            return_value=Mock(fonts=atlas),
        ),
        patch("punt_lux.display.terminal.font.imgui.ImFontConfig", side_effect=Mock),
        patch.object(font.TerminalFont, "font"),
    ):
        font.TerminalFont.load()
    paths = [call.args[0] for call in atlas.add_font_from_file_ttf.call_args_list]
    assert paths[0] == str(font._MONO)
    assert set(paths[1:]) == (linux if fallbacks else set())
    for call in atlas.add_font_from_file_ttf.call_args_list[1:]:
        config = call.args[2]
        assert config.merge_mode
        if "Emoji" in call.args[0]:
            assert config.font_loader_flags == font._FREETYPE_LOAD_COLOR


def test_missing_primary_font_leaves_ui_font_in_place() -> None:
    with (
        patch("punt_lux.display.terminal.font.Path.exists", return_value=False),
        patch("punt_lux.display.terminal.font.imgui.get_io") as get_io,
    ):
        font.TerminalFont.load()
    get_io.assert_not_called()


# Claude Code's tree corner and mode arrows, and a joined-squares mark.
_SYMBOLS = (0x23BF, 0x23F5, 0x23FA, 0x29C9)
_SYSTEM_SYMBOLS = (
    Path("/System/Library/Fonts/Apple Symbols.ttf"),
    Path("/System/Library/Fonts/Supplemental/STIXTwoMath.otf"),
)


@pytest.mark.skipif(
    not all(path.is_file() for path in _SYSTEM_SYMBOLS),
    reason="macOS symbol fonts are not installed",
)
@pytest.mark.parametrize("codepoint", _SYMBOLS, ids=hex)
def test_the_terminal_font_has_a_glyph_for_each_symbol(
    codepoint: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    imgui.create_context()
    try:
        io = imgui.get_io()
        io.set_ini_filename(None)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        monkeypatch.setattr(font.TerminalFont, "font", None)
        font.TerminalFont.load()
        loaded = font.TerminalFont.font
        assert loaded is not None
        assert loaded.is_glyph_in_font(codepoint)
    finally:
        imgui.destroy_context()
