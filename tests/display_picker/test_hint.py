"""The hint line names the arrow keys by their symbols, in fonts Lux ships."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from tests.display_picker.menus import services
from tests.display_picker.picker_display import PickerDisplay

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[PickerDisplay]:
    picker = PickerDisplay(monkeypatch)
    picker.screen.frames(2)
    yield picker
    picker.screen.destroy()


def test_the_hint_shows_arrows_not_words(
    display: PickerDisplay, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawn: list[str] = []
    draw = imgui.text_disabled

    def record(text: str) -> None:
        drawn.append(text)
        draw(text)

    display.menus(services(atlas=()))
    display.open()
    monkeypatch.setattr(imgui, "text_disabled", record)

    display.screen.frames(1)

    hint = drawn[drawn.index("↑↓") :]
    assert hint == [
        "↑↓",
        "move",
        "Tab",
        "←→",
        "other list",
        "Return",
        "start",
        "Esc",
        "cancel",
    ]


@pytest.mark.parametrize(
    "face", [InterfaceFace.nearest("inter").files.regular.path, FontLoader.SYMBOLS]
)
def test_the_shipped_faces_have_the_arrows(
    display: PickerDisplay, face: object
) -> None:
    font = imgui.get_io().fonts.add_font_from_file_ttf(str(face), 14.0)

    assert all(font.is_glyph_in_font(ord(arrow)) for arrow in "←↑→↓")
