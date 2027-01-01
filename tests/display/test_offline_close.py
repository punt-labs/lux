"""A lost terminal close follows that session through Display and Hub restart."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.replica import PopupLedger, SceneReplica
from punt_lux.display.replica.offline_ends import OfflineEnds
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.messages.scene import SceneMessage

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.wire.model.messages.remote_invocation import (
        RemoteEventHandlerInvocation,
    )


@pytest.mark.parametrize("unreadable", [False, True])
def test_close_is_for_one_shell_only(tmp_path: Path, unreadable: bool) -> None:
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
    if unreadable:
        file.path.write_text("invalid", encoding="utf-8")
    warnings: list[str] = []
    before.departure.ends.open(
        file, lambda _severity, message, _context: warnings.append(message)
    )
    arrive(before, 1, "0a1b2c3d.1")
    before.departure.sweep.depart(HubId("host", 1))
    (frame,) = before.all_frames()
    before.departure.of_close(frame, events.append)
    assert not before.all_frames() and not events
    if unreadable:
        assert warnings
        assert (tmp_path / "closed.json.unread").read_text(
            encoding="utf-8"
        ) == "invalid"
    after = SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _: None)
    now = 0.0
    ends = OfflineEnds(clock=lambda: now)
    ends.open(file, lambda _severity, _message, _context: None)
    arrive(after, 2, "0a1b2c3d.2")
    (other,) = after.all_frames()
    assert not ends.reconcile(other, events.append)
    assert not events
    arrive(after, 2, "0a1b2c3d.1")
    (restored,) = after.all_frames()
    assert ends.reconcile(restored, events.append)
    assert ends.reconcile(restored, events.append)
    (end,) = events
    assert end.action == "frame_end"
    assert end.value == {"boot": "2", "serial": 1}
    now = 1.5
    assert ends.reconcile(restored, events.append)
    assert events == [end, end]
    now = 2.6
    assert ends.reconcile(restored, events.append)
    assert len(events) == 2
    ends.removed(
        HubScopedKey(HubId("host", 2), name),
        SceneMessage(
            id=name,
            frame_id=name,
            elements=[],
            frame_generation=FrameGeneration(boot="2", serial=1),
        ),
    )
    assert file.read() == {"closed": []}
    now = 100.0
    assert not ends.reconcile(restored, events.append)
    assert len(events) == 2
