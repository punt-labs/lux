"""PictureView: fit, zoom at a point, pan, and what starts a view over."""

from __future__ import annotations

import pytest

from punt_lux.display.images.extent import Extent
from punt_lux.display.images.picture_view import PictureView

_PICTURE = Extent(1000.0, 500.0)
_ROOM = Extent(500.0, 400.0)


def _view(source: str = "a", room: Extent = _ROOM) -> PictureView:
    view = PictureView()
    view.show(source, _PICTURE, room)
    return view


def test_a_new_view_fits_the_picture_and_centres_it() -> None:
    view = _view()

    assert (view.zoom, view.origin()) == (0.5, (0.0, 75.0))


def test_a_small_picture_is_never_enlarged_to_fit() -> None:
    view = PictureView()
    view.show("icon", Extent(64.0, 64.0), _ROOM)

    assert view.zoom == 1.0


def test_zoom_keeps_the_point_under_the_pointer_still() -> None:
    view = _view()
    view.zoom_by(4.0, (100.0, 200.0))  # picture pixel (200, 250) at zoom 0.5
    left, top = view.origin()

    assert (left + 200 * view.zoom, top + 250 * view.zoom) == (100.0, 200.0)


def test_a_pan_moves_the_picture_with_the_pointer() -> None:
    view = _view()
    view.actual_size()
    before = view.origin()
    view.pan(30.0, 20.0)

    assert view.origin() == (before[0] + 30.0, before[1] + 20.0)


def test_a_pan_past_the_edge_leaves_no_gap_and_no_debt() -> None:
    view = _view()
    view.actual_size()
    view.pan(5000.0, 0.0)
    view.pan(-10.0, 0.0)

    assert view.origin()[0] == -10.0


@pytest.mark.parametrize("act", ["zoom", "pan"])
def test_a_view_the_user_touched_is_not_refitted(act: str) -> None:
    view = _view()
    if act == "zoom":
        view.zoom_about_middle(2.0)
    else:
        view.actual_size()
        view.pan(10.0, 0.0)
    zoom = view.zoom
    view.show("a", _PICTURE, Extent(900.0, 700.0))

    assert view.zoom == zoom


def test_an_untouched_view_is_refitted_when_its_room_changes() -> None:
    view = _view()
    view.show("a", _PICTURE, Extent(250.0, 400.0))

    assert view.zoom == 0.25


def test_an_equal_source_sent_again_keeps_zoom_and_position() -> None:
    view = _view("same picture")
    view.zoom_by(3.0, (10.0, 10.0))
    before = (view.zoom, view.origin())
    view.show("".join(["same ", "picture"]), _PICTURE, _ROOM)

    assert (view.zoom, view.origin()) == before


def test_a_different_picture_starts_fitted() -> None:
    view = _view()
    view.zoom_about_middle(3.0)
    view.show("b", _PICTURE, _ROOM)

    assert (view.is_fitted, view.zoom) == (True, 0.5)


def test_fit_returns_to_the_whole_picture() -> None:
    view = _view()
    view.zoom_by(5.0, (0.0, 0.0))
    view.fit()

    assert (view.zoom, view.origin()) == (0.5, (0.0, 75.0))


def test_actual_size_draws_one_screen_pixel_per_picture_pixel() -> None:
    view = _view()
    view.actual_size()

    assert view.shown() == _PICTURE
