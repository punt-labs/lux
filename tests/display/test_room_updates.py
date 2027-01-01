"""The Display sends only current decisions across a disconnected interval."""

from __future__ import annotations

from punt_lux.display.tiling.tile_action import MoveToRoom
from punt_lux.wire.model.elements.terminal import TerminalElement
from tests.display.test_frame_origin_rooms import _HUB, _SESSION, _Desk


def test_reconnect_confirms_unchanged_nonterminal_for_new_dial() -> None:
    desk = _Desk()
    desk.send("panel", origin=_SESSION)
    held = desk.scenes.frame("panel", _HUB)
    assert held
    scene = held.scenes[held.scene_order[0]]
    before = len(desk.events)
    desk.scenes.handle_framed_scene(scene, owner_fd=2, hub=_HUB)
    desk.render()
    assert len(desk.events) == before + 1
    assert desk.events[-1].element_id == "panel"


def test_disconnect_sends_only_latest_room_on_return() -> None:
    desk = _Desk()
    (original,) = desk.events
    desk.scenes.departure.sweep.depart(_HUB)
    desk.tiles.apply(MoveToRoom(2))
    desk.go(2)
    desk.tiles.apply(MoveToRoom(3))
    desk.render()
    assert desk.events == [original]
    desk.send("term", TerminalElement(id="t", session=_SESSION))
    assert desk.room("term") == 3
    restored = desk.events[-1]
    assert len(desk.events) == 2
    assert restored.value["room"] != original.value["room"]
    assert restored.value["user_placed"]
