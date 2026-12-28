"""FontLoader -- what is put in the atlas, how, and what a machine may lack."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from unittest.mock import MagicMock

import pytest

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.settings import INTERFACE_SIZE, SettingsStore
from punt_lux.display.terminal.fallback_fonts import FallbackFonts
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.typeface import FaceFiles
from punt_lux.display.window_fonts import WindowFonts

if TYPE_CHECKING:
    from pathlib import Path

    from imgui_bundle import imgui

# ImGuiFreeTypeLoaderFlags_ForceAutoHint: FreeType's own hinter, not the font's.
FORCE_AUTO_HINT = 1 << 2


@final
class _Atlas:
    """Record each font added: its file name, its hinting and whether it merges."""

    added: list[tuple[str, int, bool]]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.added = []
        return self

    def add_font_from_file_ttf(
        self, path: str, _size: float, config: imgui.ImFontConfig
    ) -> object:
        name = path.rsplit("/", 1)[-1]
        self.added.append((name, config.font_loader_flags, config.merge_mode))
        return MagicMock(name=name)


@pytest.fixture
def atlas(monkeypatch: pytest.MonkeyPatch) -> _Atlas:
    atlas = _Atlas()
    io = MagicMock(fonts=atlas)
    monkeypatch.setattr("imgui_bundle.imgui.get_io", lambda: io)
    monkeypatch.setattr(FontLoader, "face", None)
    monkeypatch.setattr(FontLoader, "code", None)
    return atlas


def test_the_window_loads_the_interface_and_code_fonts_then_the_terminals(
    atlas: _Atlas, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(TerminalFont, "font", None)
    monkeypatch.setattr(TerminalFont, "_styles", {})
    monkeypatch.setattr("imgui_bundle.imgui.get_style", MagicMock())
    monkeypatch.setattr(FallbackFonts, "FACES", ())

    WindowFonts(SettingsStore()).load()

    own = [name for name, _flags, merges in atlas.added if not merges]
    assert own == [
        "Inter-Regular.ttf",
        "Inter-Bold.ttf",
        "Inter-RegularItalic.ttf",
        "Inter-BoldItalic.ttf",
        "Inconsolata-Medium.ttf",
        "JetBrainsMono-Regular.ttf",
        "JetBrainsMono-Bold.ttf",
        "JetBrainsMono-Italic.ttf",
        "JetBrainsMono-BoldItalic.ttf",
    ]


def test_a_style_drawn_in_another_is_logged_once_per_load(
    atlas: _Atlas, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    names = ("Regular.ttf", "Bold.ttf", "Oblique.ttf", "BoldOblique.ttf")
    for name in names[:2]:
        (tmp_path / name).write_bytes(b"")
    family = FaceFiles.in_directory(tmp_path, *names)

    with caplog.at_level("WARNING"):
        FontLoader.wear(InterfaceFace("core", "Core", (family,)))

    messages = [record.getMessage() for record in caplog.records]
    said = [text for text in messages if "Oblique.ttf" in text]
    assert len(said) == 2


def test_every_interface_font_is_hinted_and_has_the_symbols_behind_it(
    atlas: _Atlas,
) -> None:
    FontLoader.wear(InterfaceFace.named("inter"))

    assert all(flags & FORCE_AUTO_HINT for _name, flags, _merges in atlas.added)
    symbols = [merges for name, _, merges in atlas.added if name.startswith("DejaVu")]
    assert symbols == [True] * 4


def test_the_default_size_is_what_people_are_used_to_on_each_system() -> None:
    assert (INTERFACE_SIZE.default, FontLoader.default_size) in {
        (13.0, 13.0),  # macOS
        (10.5, 14.0),  # Linux
    }
