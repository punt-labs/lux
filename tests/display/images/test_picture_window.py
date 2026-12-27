"""PictureWindow: the size a window holding only a picture opens at."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.images.extent import Extent
from punt_lux.display.images.picture_viewer import PictureViewer
from punt_lux.display.images.picture_window import PictureWindow
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture(autouse=True)
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    popups.frames(2)
    yield popups
    popups.destroy()


def _added(width: float, height: float) -> tuple[float, float]:
    """Return what the window adds around a picture of this size."""
    size = PictureWindow(Extent(width, height)).size(imgui)
    return size[0] - width, size[1] - height


def test_the_window_adds_the_same_chrome_around_any_picture_that_fits() -> None:
    assert _added(300, 200) == _added(400, 250)


def test_the_window_is_never_narrower_than_the_buttons() -> None:
    width, _ = PictureWindow(Extent(8, 8)).size(imgui)

    assert width > PictureViewer.toolbar().width


@pytest.mark.parametrize("picture", [Extent(9000, 500), Extent(500, 9000)])
def test_a_huge_picture_opens_inside_the_screen(picture: Extent) -> None:
    size = PictureWindow(picture).size(imgui)

    screen = imgui.get_main_viewport().work_size
    assert size[0] <= screen.x
    assert size[1] <= screen.y
