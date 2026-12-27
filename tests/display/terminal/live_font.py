"""The terminal's font over a live ImGui, for tests; each leaves it as it was."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.settings import SettingsStore
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.terminal_text import TerminalText

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["kept_font", "text"]


@pytest.fixture
def kept_font(monkeypatch: pytest.MonkeyPatch) -> None:
    """Put back, after the test, everything ``TerminalFont`` holds on its class."""
    for held in ("font", "size", "_em", "_line_height"):
        monkeypatch.setattr(TerminalFont, held, getattr(TerminalFont, held))
    for held in ("_styles", "_struck_twice", "_loaded"):
        monkeypatch.setattr(TerminalFont, held, getattr(TerminalFont, held))
    # Unset until a font is first loaded; then the test's own is removed again.
    fallbacks = getattr(TerminalFont, "_fallbacks", None)
    monkeypatch.setattr(TerminalFont, "_fallbacks", fallbacks, raising=False)


@pytest.fixture
def text(kept_font: None) -> Iterator[TerminalText]:
    """The terminal's font at 13 pt in a live ImGui with no window, not loaded yet.

    The size is chosen here because the default is another one on Linux.
    """
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(1200, 900)
    io.delta_time = 1 / 60
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default_bitmap()
    made = TerminalText.from_store(SettingsStore())
    made._size.choose(13.0)
    yield made
    imgui.destroy_context(context)
