"""An explicit move survives restart without turning every panel into a seat."""

from __future__ import annotations

from dataclasses import replace

import pytest

from punt_lux.display.tiling.layout_snapshot import LayoutSnapshot
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.tile_action import MoveToRoom
from tests.display.tiling.test_saved_places import REGION, A, B, layout_of, restarted


def test_user_move_and_auto_placement_remain_distinct() -> None:
    layout = layout_of(A, B)
    layout.apply(MoveToRoom(3))
    after = restarted(layout)
    after.sync([A, B], REGION)
    places = {place.place: place for place in after.snapshot().places}
    assert places[PlaceKey.of(B)].user_placed
    assert not places[PlaceKey.of(A)].user_placed
    after.sync([A], REGION, closed=[B])
    after.sync([A, B], REGION)
    assert all(not p.user_placed for p in after.snapshot().places)


def test_room_number_cannot_alias_a_different_saved_identity() -> None:
    saved = layout_of(A).snapshot()
    first, second, *rest = saved.rooms
    for invalid in (replace(second, id=first.id), replace(second, number=first.number)):
        bad = replace(saved, rooms=(first, invalid, *rest))
        with pytest.raises(ValueError, match="duplicate"):
            LayoutSnapshot.from_dict(bad.to_dict())


def test_legacy_placement_references_migrate_together_once() -> None:
    saved = layout_of(A).snapshot()
    one, *rest = saved.rooms
    legacy = replace(
        saved,
        rooms=(replace(one, id="old"), *rest),
        places=(replace(saved.places[0], room="old"),),
    )
    migrated = legacy.permanent_ids()
    assert migrated.places[0].room == migrated.rooms[0].id != "old"
    assert migrated.permanent_ids() == migrated


def test_docked_panel_never_recovers_from_a_recycled_number() -> None:
    layout = layout_of(A)
    layout.sync([], REGION, docked=[A])
    saved = layout.snapshot()
    one, *rest = saved.rooms
    reused = replace(saved, rooms=(replace(one, id="c" * 32), *rest))
    with pytest.raises(ValueError, match="no such room"):
        LayoutSnapshot.from_dict(reused.to_dict())
