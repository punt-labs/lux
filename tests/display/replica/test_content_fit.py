"""``ContentFit`` -- a content-sized frame refits on a change until the user resizes."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.replica.content_fit import ContentFit


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000.0, 800.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def _width_after(heights: list[float]) -> float:
    """Follow content of these heights, 200 wide, in a window capped at 300 tall."""
    fit, width = ContentFit(), 0.0
    for height in heights:
        imgui.new_frame()
        imgui.set_next_window_size_constraints((50.0, 50.0), (900.0, 300.0))
        imgui.begin("fitted")
        fit.follow(imgui.internal.get_current_window(), imgui)
        imgui.dummy(imgui.ImVec2(200.0, height))
        width = imgui.get_window_size().x
        imgui.end()
        imgui.end_frame()
    return width


def test_a_new_content_size_asks_for_a_refit() -> None:
    assert ContentFit().must_refit(100.0, user_resizing=False) is True


def test_the_same_content_size_asks_for_nothing() -> None:
    fit = ContentFit()
    fit.must_refit(100.0, user_resizing=False)

    assert fit.must_refit(100.0, user_resizing=False) is False


def test_a_changed_content_size_asks_again() -> None:
    fit = ContentFit()
    fit.must_refit(100.0, user_resizing=False)

    assert fit.must_refit(300.0, user_resizing=False) is True


def test_a_user_resize_stops_every_later_refit() -> None:
    fit = ContentFit()
    fit.must_refit(100.0, user_resizing=True)

    assert fit.must_refit(300.0, user_resizing=False) is False


def test_a_scrollbar_widens_the_frame_once() -> None:
    fit = ContentFit()

    assert fit.width_for_scrollbar(has_scrollbar=True, bar=14.0) == 14.0
    assert fit.width_for_scrollbar(has_scrollbar=True, bar=14.0) == 0.0


def test_the_scrollbar_leaving_gives_the_width_back() -> None:
    fit = ContentFit()
    fit.width_for_scrollbar(has_scrollbar=True, bar=14.0)

    assert fit.width_for_scrollbar(has_scrollbar=False, bar=14.0) == -14.0


@pytest.mark.usefixtures("context")
def test_a_scrollbar_on_the_way_to_the_first_size_leaves_no_room_behind() -> None:
    padding = 2.0 * imgui.get_style().window_padding.x

    assert _width_after([900.0, 900.0, *[100.0] * 8]) == 200.0 + padding


@pytest.mark.usefixtures("context")
def test_a_frame_that_opens_scrolling_has_room_for_one_scrollbar() -> None:
    style = imgui.get_style()
    chrome = 2.0 * style.window_padding.x + style.scrollbar_size

    assert _width_after([900.0] * 10) == 200.0 + chrome
