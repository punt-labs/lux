"""Placement messages name a showing and order decisions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.room_placement import RoomPlacement


def test_placement_codec_and_order() -> None:
    generation = FrameGeneration(boot="b", serial=1)
    placement = RoomPlacement(
        generation=generation,
        serial=4,
        room="a" * 32,
        layout_id="d" * 32,
        minimized=False,
    )
    event = placement.event("frame", "scene", "hub")
    wire = RemoteEventHandlerInvocation.from_dict(event.to_dict())
    assert wire.hub_token is None
    assert RoomPlacement.model_validate(wire.value) == placement
    assert not placement.supersedes(placement)
    assert placement.matches(generation, placement.room, minimized=False)
    assert not placement.matches(generation, placement.room, minimized=True)
    assert placement.supersedes(placement.model_copy(update={"serial": 3}))
    assert not placement.supersedes(placement.model_copy(update={"serial": 5}))
    for invalid in (
        {"room": "1"},
        {"layout_id": "a-b"},
        {"serial": True},
        {"serial": 0},
        {"minimized": "true"},
        {"user_placed": 1},
    ):
        with pytest.raises(ValidationError):
            RoomPlacement.model_validate(placement.model_dump() | invalid)
