"""NeighbourSteps -- which actions are its chords, and what an edge does."""

from __future__ import annotations

from punt_lux.display.tiling.focus_ring import FocusRing
from punt_lux.display.tiling.neighbour_steps import NeighbourSteps
from punt_lux.display.tiling.rooms import Rooms
from punt_lux.display.tiling.tile_action import TileAction
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey


def test_only_focus_and_swap_are_its_chords() -> None:
    steps = NeighbourSteps(Rooms(None), FocusRing())

    assert steps.handles(TileAction.FOCUS_LEFT)
    assert steps.handles(TileAction.SWAP_DOWN)
    assert not steps.handles(TileAction.CLOSE)


def test_a_frame_without_a_tile_steps_nowhere() -> None:
    selected: list[HubScopedKey] = []
    steps = NeighbourSteps(Rooms(None), FocusRing())
    frame = HubScopedKey(HubId.stub(), "floating")

    steps.take(frame, TileAction.FOCUS_LEFT, selected.append)

    assert selected == []
