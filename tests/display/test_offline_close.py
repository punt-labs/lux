"""A lost terminal close follows that session through Display and Hub restart."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.replica import PopupLedger, SceneReplica
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.messages.scene import SceneMessage

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.wire.model.messages.remote_invocation import (
        RemoteEventHandlerInvocation,
    )


def test_close_is_for_one_shell_only(tmp_path: Path) -> None:
    file = RoomsFile(tmp_path / "closed.json")
    events: list[RemoteEventHandlerInvocation] = []
    name = "pty\x1fterminal-0a1b2c3d.1"

    def arrive(scenes: SceneReplica, pid: int, session: str) -> None:
        msg = SceneMessage(
            id=name,
            frame_id=name,
            frame_end_action="owner",
            frame_generation=FrameGeneration(boot=str(pid), serial=1),
            elements=[TerminalElement(id="shell", session=session)],
        )
        scenes.handle_framed_scene(msg, owner_fd=pid, hub=HubId("host", pid))

    before = SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _: None)
    before.departure.ends.open(file, lambda *_: None)
    arrive(before, 1, "0a1b2c3d.1")
    before.departure.sweep.depart(HubId("host", 1))
    (frame,) = before.all_frames()
    before.departure.of_close(frame, events.append)
    assert not before.all_frames() and not events
    after = SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _: None)
    after.departure.ends.open(file, lambda *_: None)
    arrive(after, 2, "0a1b2c3d.2")
    (other,) = after.all_frames()
    assert not after.departure.ends.reconcile(other, events.append)
    assert not events
    arrive(after, 2, "0a1b2c3d.1")
    (restored,) = after.all_frames()
    assert after.departure.ends.reconcile(restored, events.append)
    assert after.departure.ends.reconcile(restored, events.append)
    (end,) = events
    assert end.action == "frame_end"
    assert end.value == {"boot": "2", "serial": 1}
