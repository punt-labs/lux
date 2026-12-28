"""FloatGeometry: the rect a frame last floated at, and when it returns from a tile."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

from punt_lux.display.float_geometry import FloatGeometry
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

_HUB = HubId("hub.example.com", 4242)
_A = HubScopedKey(_HUB, "a")
_B = HubScopedKey(_HUB, "b")
_C = HubScopedKey(_HUB, "c")
_RECT = Rect(10.0, 20.0, 300.0, 200.0)
_SEED = Rect(1.0, 2.0, 3.0, 4.0)
_TILE = Placement(Mode.TILED, Rect(0.0, 0.0, 900.0, 700.0))
_FLOATING = Placement(Mode.FLOATING, _SEED)
_FREE = Placement.free()


def _tile_then_float(geometry: FloatGeometry, floating: Placement) -> Placement:
    geometry.decide(_A, _TILE)
    return geometry.decide(_A, floating)


def test_a_frame_returns_to_its_rect_once_after_it_painted_as_a_tile() -> None:
    geometry = FloatGeometry()
    geometry.remember(_A, _RECT, is_open=True)

    returned = _tile_then_float(geometry, _FREE)

    assert returned == Placement(Mode.RETURNING, _RECT)
    assert geometry.decide(_A, _FREE) == _FREE


def test_a_key_floated_frame_that_never_floated_returns_to_its_seed() -> None:
    assert _tile_then_float(FloatGeometry(), _FLOATING) == Placement(
        Mode.RETURNING, _SEED
    )


def test_a_free_frame_that_was_a_tile_and_never_floated_is_placed_free_again() -> None:
    assert _tile_then_float(FloatGeometry(), _FREE).mode is Mode.FREE_AGAIN


def test_a_frame_that_never_tiled_is_left_alone() -> None:
    assert FloatGeometry().decide(_A, _FLOATING) == _FLOATING


def test_the_last_painted_rect_is_the_one_restored() -> None:
    geometry = FloatGeometry()
    geometry.remember(_A, Rect(0.0, 0.0, 1.0, 1.0), is_open=True)
    geometry.remember(_A, _RECT, is_open=True)

    assert _tile_then_float(geometry, _FREE).rect == _RECT


def test_a_collapsed_frames_title_bar_is_not_remembered_as_its_size() -> None:
    geometry = FloatGeometry()
    geometry.remember(_A, _RECT, is_open=True)
    geometry.remember(_A, Rect(10.0, 20.0, 300.0, 19.0), is_open=False)

    assert _tile_then_float(geometry, _FREE).rect == _RECT


def test_a_frame_removed_while_tiled_is_placed_free_again_when_it_floats() -> None:
    geometry = FloatGeometry()
    geometry.decide(_A, _TILE)
    geometry.keep_only([_B])

    assert geometry.decide(_A, _FREE).mode is Mode.FREE_AGAIN
    assert geometry.decide(_A, _FREE) == _FREE


def test_a_closed_frame_floating_again_keeps_no_remembered_rect() -> None:
    geometry = FloatGeometry()
    geometry.remember(_A, _RECT, is_open=True)
    geometry.decide(_A, _TILE)
    geometry.forget(_A)

    assert geometry.decide(_A, _FLOATING) == Placement(Mode.RETURNING, _SEED)


def test_a_frame_that_never_left_keeps_the_size_the_user_gave_it() -> None:
    geometry = FloatGeometry()
    geometry.remember(_A, _RECT, is_open=True)
    geometry.decide(_A, _TILE)
    geometry.keep_only([_A])

    assert geometry.decide(_A, _FREE) == Placement(Mode.RETURNING, _RECT)


def test_a_frame_that_was_lost_returns_to_where_it_floated() -> None:
    geometry = FloatGeometry()
    geometry.remember(_A, _RECT, is_open=True)

    geometry.keep_only([_B])

    assert geometry.decide(_A, _FREE) == Placement(Mode.RETURNING, _RECT)


def test_saved_rects_place_a_restored_floating_frame() -> None:
    before = FloatGeometry()
    before.remember(_A, _RECT, is_open=True)
    after = FloatGeometry()

    after.restore(before.rects)

    assert after.decide(_A, _FLOATING) == Placement(Mode.RETURNING, _RECT)


def test_a_restored_rect_outside_the_area_is_brought_inside_it() -> None:
    geometry = FloatGeometry()
    geometry.restore({PlaceKey.of(_A): Rect(900, 500, 300, 700)})
    geometry.fit(Rect(0, 20, 1000, 600))

    assert geometry.decide(_A, _FLOATING).rect == Rect(700, 20, 300, 600)


def test_frames_that_open_anew_in_one_pass_take_places_of_their_own() -> None:
    geometry = FloatGeometry()
    shared = Rect(30, 40, 400, 300)
    geometry.restore(
        {PlaceKey.of(_A): shared, PlaceKey.of(_B): shared, PlaceKey.of(_C): shared},
        opening_anew={PlaceKey.of(_A), PlaceKey.of(_B)},
    )

    corners = [geometry.decide(f, _FREE).rect for f in (_A, _B, _C)]

    assert [(c.x, c.y) for c in corners] == [(60, 70), (90, 100), (30, 40)]


def test_a_frame_that_opens_anew_in_the_far_corner_steps_back_from_it() -> None:
    geometry = FloatGeometry()
    shared = Rect(600, 300, 400, 300)
    geometry.restore(
        {PlaceKey.of(_A): shared, PlaceKey.of(_B): shared},
        opening_anew={PlaceKey.of(_A)},
    )
    geometry.fit(Rect(0, 0, 1000, 600))

    corner = geometry.decide(_A, _FREE).rect

    assert (corner.x, corner.y) == (570, 270)


def test_a_briefly_small_area_does_not_change_the_saved_rect() -> None:
    saved = Rect(200, 100, 300, 600)
    geometry = FloatGeometry()
    geometry.restore({PlaceKey.of(_A): saved})
    geometry.fit(Rect(0, 0, 1000, 400))
    shown = geometry.decide(_A, _FREE).rect
    geometry.remember(_A, shown, is_open=True)

    assert (shown.height, geometry.rects[PlaceKey.of(_A)]) == (400, saved)


def test_a_held_frame_gets_its_size_back_when_the_area_grows() -> None:
    saved = Rect(200, 100, 300, 600)
    geometry = FloatGeometry()
    geometry.restore({PlaceKey.of(_A): saved})
    geometry.fit(Rect(0, 0, 1000, 400))
    geometry.remember(_A, geometry.decide(_A, _FREE).rect, is_open=True)

    geometry.fit(Rect(0, 30, 1000, 740))

    assert geometry.decide(_A, _FREE) == Placement(Mode.RETURNING, saved)


def test_a_held_frame_the_user_moves_keeps_where_they_put_it() -> None:
    geometry = FloatGeometry()
    geometry.restore({PlaceKey.of(_A): Rect(200, 100, 300, 600)})
    geometry.fit(Rect(0, 0, 1000, 400))
    geometry.decide(_A, _FREE)
    moved = Rect(10, 20, 300, 350)
    geometry.remember(_A, moved, is_open=True)
    geometry.fit(Rect(0, 30, 1000, 740))

    assert (geometry.decide(_A, _FREE), geometry.rects[PlaceKey.of(_A)]) == (
        _FREE,
        moved,
    )


def test_the_window_being_painted_is_remembered_as_where_the_frame_floats() -> None:
    geometry = FloatGeometry()
    imgui = Mock()
    imgui.get_window_pos.return_value = SimpleNamespace(x=_RECT.x, y=_RECT.y)
    imgui.get_window_size.return_value = SimpleNamespace(x=_RECT.width, y=_RECT.height)

    geometry.remember_painted(_A, imgui, is_open=True)

    assert _tile_then_float(geometry, _FREE) == Placement(Mode.RETURNING, _RECT)


def test_a_frame_opening_anew_keeps_its_saved_rect_until_it_floats() -> None:
    geometry = FloatGeometry()
    place = PlaceKey.of(_A)
    geometry.restore({place: _RECT}, opening_anew={place})
    assert geometry.rects == {place: _RECT}

    assert geometry.decide(_A, _FREE) == Placement(
        Mode.FREE_AGAIN, Rect(_RECT.x, _RECT.y, 0.0, 0.0)
    )
    assert geometry.decide(_A, _FREE) == _FREE
