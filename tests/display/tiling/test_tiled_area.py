"""TiledArea: the tiles over a region, their rects kept up to date."""

from __future__ import annotations

from collections.abc import MutableMapping

from punt_lux.display.tiling.direction import Direction
from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.tiled_area import TiledArea
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

REGION = Rect(0, 0, 1000, 600)
LEFT_HALF = Rect(0, 0, 500, 600)
RIGHT_HALF = Rect(500, 0, 500, 600)
A = HubScopedKey(HubId.stub(), "a")
B = HubScopedKey(HubId.stub(), "b")
C = HubScopedKey(HubId.stub(), "c")


def _pair() -> TiledArea:
    area = TiledArea(Gaps.none())
    area.fit(REGION)
    area.insert(A, ())
    area.insert(B, (B, A))
    return area


def test_insert_splits_and_gives_both_rects() -> None:
    assert dict(_pair().rects) == {A: LEFT_HALF, B: RIGHT_HALF}


def test_insert_splits_the_first_tiled_frame_in_recent() -> None:
    area = _pair()
    area.insert(C, (C, B, A))
    assert area.rects[A] == LEFT_HALF


def test_fit_moves_the_tiles_into_the_new_region() -> None:
    area = _pair()
    area.fit(Rect(0, 0, 800, 600))
    assert area.rects[B] == Rect(400, 0, 400, 600)


def test_remove_gives_the_space_to_the_sibling() -> None:
    area = _pair()
    area.remove(B)
    assert dict(area.rects) == {A: REGION}
    assert B not in area


def test_swap_exchanges_the_rects() -> None:
    area = _pair()
    area.swap(A, B)
    assert dict(area.rects) == {A: RIGHT_HALF, B: LEFT_HALF}


def test_toggle_split_stacks_the_tiles() -> None:
    area = _pair()
    area.toggle_split(A)
    assert area.rects[B] == Rect(0, 300, 1000, 300)


def test_neighbours_are_found_by_direction() -> None:
    assert _pair().neighbours(A, Direction.RIGHT) == (B,)


def test_rects_cannot_be_written_by_a_caller() -> None:
    assert not isinstance(_pair().rects, MutableMapping)
