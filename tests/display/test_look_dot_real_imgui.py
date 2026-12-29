"""A shown scene that asks for a look dots its frame on the real Display."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    import pytest

_TEXT: dict[str, object] = {"kind": "text", "id": "t", "content": "x"}


def _two_frames(monkeypatch: pytest.MonkeyPatch) -> RealImguiPopups:
    ui = RealImguiPopups(monkeypatch)
    ui.show_wire("a", _TEXT)
    ui.frames(4)
    ui.show_wire("b", {**_TEXT, "id": "u"})
    ui.frames(4)
    ui.layout.raised(ui.key("b"))
    ui.frames(4)
    return ui


def test_asking_dots_the_frame_and_leaves_the_selection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ui = _two_frames(monkeypatch)
    ui.show_wire("a", _TEXT, worth_a_look=True)
    ui.frames(4)

    assert ui.layout.is_unlooked(ui.key("a"))
    assert ui.layout.selected == ui.key("b")


def test_an_ordinary_reshow_sets_no_dot(monkeypatch: pytest.MonkeyPatch) -> None:
    ui = _two_frames(monkeypatch)
    ui.show_wire("a", _TEXT)
    ui.frames(4)

    assert not ui.layout.is_unlooked(ui.key("a"))


def test_a_click_in_the_frame_takes_the_dot_away(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ui = _two_frames(monkeypatch)
    ui.show_wire("a", _TEXT, worth_a_look=True)
    ui.frames(4)

    ui.click_in("a", dx=60, dy=60)

    assert not ui.layout.is_unlooked(ui.key("a"))
