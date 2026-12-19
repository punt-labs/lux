"""The Hub owes an owner only the ends of the showing that is still current."""

from __future__ import annotations

from punt_lux.hub.frame_end_outcome import FrameEnded
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Rig

_OWNER = ConnectionId("agent-1")
_FRAME = ConnectionScopedId.compose(_OWNER, "board")


def _show(rig: Rig) -> None:
    shown = rig.show(_OWNER, "s1", end_action="owner")
    assert not isinstance(shown, OpError), shown


def test_reshow_drops_owed_end_of_older_showing() -> None:
    rig = Rig(GracePeriod.default())
    leg = rig.connect(_OWNER)
    _show(rig)
    rig.disconnect(_OWNER, leg)
    ended = rig.factory.display.frames.end_current(_FRAME)
    assert isinstance(ended, FrameEnded), ended
    frames = rig.factory.display.frames
    assert len(frames.owed_ends(_OWNER)) == 1

    rig.connect(_OWNER)
    _show(rig)

    assert frames.owed_ends(_OWNER) == ()


def test_owed_end_of_another_frame_survives_a_reshow() -> None:
    rig = Rig(GracePeriod.default())
    leg = rig.connect(_OWNER)
    shown = rig.show(_OWNER, "s2", frame="other", end_action="owner")
    assert not isinstance(shown, OpError), shown
    rig.disconnect(_OWNER, leg)
    frames = rig.factory.display.frames
    frames.end_current(ConnectionScopedId.compose(_OWNER, "other"))
    rig.connect(_OWNER)

    _show(rig)

    assert [end.frame_id for end in frames.owed_ends(_OWNER)] == ["other"]
