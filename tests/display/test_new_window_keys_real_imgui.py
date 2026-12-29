"""A window that arrives in the Room on screen leaves the keys where they are."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from punt_lux.display.renderers.input_text_renderer import InputTextRenderer
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    import pytest

    from punt_lux.wire.model.elements.input_text import InputTextElement


def _type(ui: RealImguiPopups, letter: str) -> None:
    imgui.get_io().add_input_character(ord(letter))
    ui.frames(3)


def _committed(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Record each input's committed text, by element id."""
    sent: list[tuple[str, str]] = []

    def record(
        elem: InputTextElement, arbiter: object, gate: object, text: str
    ) -> None:
        sent.append((elem.id, text))

    monkeypatch.setattr(InputTextRenderer, "_commit", staticmethod(record))
    return sent


def _press_return(ui: RealImguiPopups) -> None:
    for is_down in (True, False):
        imgui.get_io().add_key_event(imgui.Key.enter, is_down)
        ui.frames(3)


def _typing_in_a(monkeypatch: pytest.MonkeyPatch) -> RealImguiPopups:
    ui = RealImguiPopups(monkeypatch)
    ui.show_input("a")
    ui.frames(6)
    ui.click_in("a", dx=40, dy=26)
    _type(ui, "x")
    return ui


def test_the_next_key_still_reaches_the_window_being_typed_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = _committed(monkeypatch)
    ui = _typing_in_a(monkeypatch)

    ui.show_input("b")
    ui.frames(6)
    _type(ui, "y")
    _press_return(ui)

    assert sent == [("a-input", "xy")]
    assert ui.layout.selected == ui.key("a")
    assert ui.layout.is_unlooked(ui.key("b"))


def test_a_window_that_lands_under_the_pointer_takes_the_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ui = _typing_in_a(monkeypatch)
    window = ui.frame_window("a")
    imgui.get_io().add_mouse_pos_event(
        window.pos.x + window.size.x * 0.75, window.pos.y + window.size.y / 2
    )
    ui.frames(3)

    ui.show_input("b")  # splits a's tile, so it lands where the pointer rests
    ui.frames(6)

    assert ui.layout.selected == ui.key("b")
    assert not ui.layout.is_unlooked(ui.key("b"))
