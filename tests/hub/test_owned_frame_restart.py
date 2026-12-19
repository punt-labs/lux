"""A Hub restart never revives an owned frame (DES-109)."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.owner_counts import PushNumber
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Rig

_OWNER = ConnectionId("agent-1")


def test_restart_does_not_restore_owned_frame() -> None:
    before = Rig(GracePeriod.default())
    before.connect(_OWNER)
    shown = before.show(_OWNER, "s1")
    assert not isinstance(shown, OpError), shown
    assert before.holds_content(_OWNER, "s1")

    after = Rig(GracePeriod.default())
    after.connect(_OWNER)
    ready = after.factory.lifecycle.ready_frame(_OWNER)

    assert not after.holds_content(_OWNER, "s1")
    assert (ready.kept_frames, ready.owed_ends) == ((), ())


def test_a_restarted_hub_numbers_the_next_showing_under_a_new_boot() -> None:
    before = Rig(GracePeriod.default())
    before.connect(_OWNER)
    first = before.show(_OWNER, "s1")
    after = Rig(GracePeriod.default())
    after.connect(_OWNER)
    second = after.show(_OWNER, "s1")

    assert not isinstance(first, OpError)
    assert not isinstance(second, OpError)
    assert first.frame_generation is not None
    assert second.frame_generation is not None
    assert first.frame_generation.boot != second.frame_generation.boot


def test_a_push_after_a_restart_is_refused_and_opens_nothing() -> None:
    after = Rig(GracePeriod.default())
    after.connect(_OWNER)

    push = after.show(_OWNER, "s1", push=PushNumber(nonce="a", number=1))

    assert isinstance(push, OpError)
    assert push.frame_gone()
    assert not after.holds_content(_OWNER, "s1")
