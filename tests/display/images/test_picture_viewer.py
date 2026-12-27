"""PictureViewer: the four buttons, and refitting when the window changes size."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

import pytest
from imgui_bundle import ImVec2, imgui

from tests.display.images.painted_picture import (
    FakeTextures,
    Quad,
    painted_quad,
    picture_file,
)
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


class _Viewer:
    """One 1280x800 picture in a window, its buttons found by label."""

    _display: RealImguiPopups
    _textures: FakeTextures
    _buttons: dict[str, ImVec2]

    def __new__(cls, monkeypatch: pytest.MonkeyPatch, folder: Path) -> Self:
        self = super().__new__(cls)
        self._textures = FakeTextures(monkeypatch)
        self._display = RealImguiPopups(monkeypatch)
        self._buttons = {}
        self._watch_buttons(monkeypatch)
        path = picture_file(folder, 1280, 800)
        self._display.show_wire(
            "pic", {"kind": "image", "id": "p", "path": path}, size=(640, 600)
        )
        self._display.frames(8)
        return self

    def _watch_buttons(self, monkeypatch: pytest.MonkeyPatch) -> None:
        button = imgui.button

        def record(label: str) -> bool:
            pressed = button(label)
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            self._buttons[label] = ImVec2((low.x + high.x) / 2, (low.y + high.y) / 2)
            return pressed

        monkeypatch.setattr(imgui, "button", record)

    def press(self, label: str) -> None:
        io = imgui.get_io()
        at = self._buttons[label]
        io.add_mouse_pos_event(at.x, at.y)
        self._display.frames(3)
        io.add_mouse_button_event(0, True)
        self._display.frames(3)
        io.add_mouse_button_event(0, False)
        self._display.frames(3)

    def resize(self, width: float, height: float) -> None:
        window = self._display.frame_window("pic")
        imgui.internal.set_window_size(window, ImVec2(width, height))
        self._display.frames(4)

    def quad(self) -> Quad:
        return painted_quad(self._textures.uploaded[-1])

    def close(self) -> None:
        self._display.destroy()


@pytest.fixture
def viewer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[_Viewer]:
    opened = _Viewer(monkeypatch, tmp_path)
    yield opened
    opened.close()


@pytest.mark.parametrize(("label", "factor"), [("+", 1.5), ("\N{MINUS SIGN}", 1 / 1.5)])
def test_a_zoom_button_steps_the_zoom(
    viewer: _Viewer, label: str, factor: float
) -> None:
    before = viewer.quad().width

    viewer.press(label)

    assert viewer.quad().width == pytest.approx(before * factor, rel=0.01)


def test_the_100_percent_button_draws_the_picture_at_its_own_size(
    viewer: _Viewer,
) -> None:
    viewer.press("100%")

    assert (viewer.quad().width, viewer.quad().height) == (1280, 800)


def test_the_fit_button_returns_to_the_whole_picture(viewer: _Viewer) -> None:
    fitted = viewer.quad()
    viewer.press("100%")

    viewer.press("Fit")

    assert viewer.quad() == fitted


def test_a_fitted_picture_is_refitted_when_the_window_is_resized(
    viewer: _Viewer,
) -> None:
    before = viewer.quad().width

    viewer.resize(440, 500)

    assert viewer.quad().width == pytest.approx(before - 200, abs=2)


def test_a_zoomed_picture_keeps_its_zoom_when_the_window_is_resized(
    viewer: _Viewer,
) -> None:
    viewer.press("+")
    before = viewer.quad().width

    viewer.resize(440, 500)

    assert viewer.quad().width == before
