"""FrameEnder -- a door reports what ending a frame actually came to.

The door result must match what the Hub did: a frame whose content was removed
is redrawn blank, an end request that was never sent is not reported as sent,
and an owner that left before it could be asked had its content removed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from unittest.mock import patch

from punt_lux.hub.call_outcomes import ProviderBusyError
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.owner_legs import OwnerLegs
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.frame_ender import FrameEnder
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.frame_end import FrameEndResult
from tests.hub.owned_frame_rig import Leg, Rig, identity
from tests.rest._fakes import Recorder

if TYPE_CHECKING:
    from punt_lux.hub.client_calls import PendingCall

_OWNER = ConnectionId("agent-1")
_CALLER = ConnectionId("door-caller")


def _hub_id(local: str) -> str:
    return ConnectionScopedId.compose(_OWNER, local)


@final
class _BusyLeg(Leg):
    """A listen leg whose session already holds its limit of pending calls."""

    def relay(
        self, service: str, operation: str, payload: dict[str, object]
    ) -> PendingCall:
        raise ProviderBusyError


@final
class _BrokenLeg(Leg):
    """A listen leg whose socket fails when the request is written."""

    def relay(
        self, service: str, operation: str, payload: dict[str, object]
    ) -> PendingCall:
        raise OSError("broken pipe")


@final
class _Setup:
    rig: Rig
    marks: Recorder
    ender: FrameEnder

    def __new__(cls, leg: Leg) -> Self:
        self = super().__new__(cls)
        self.rig = Rig(GracePeriod.default())
        self.rig.legs[_OWNER] = leg
        self.rig.factory.lifecycle.attach(_OWNER, identity("owner"), leg, UNOBSERVED)
        self.rig.show(_OWNER, "s-plain", frame="plain", lifetime="detached")
        self.rig.show(
            _OWNER, "s-owned", frame="owned", lifetime="owned", end_action="owner"
        )
        self.marks = Recorder()
        factory = self.rig.factory
        self.ender = FrameEnder(factory.display.frames, self.marks, factory.clients)
        return self


def test_a_removed_frame_is_redrawn_blank() -> None:
    setup = _Setup(Leg())

    setup.ender.end(_hub_id("plain"), _CALLER)

    assert setup.marks.dirtied == [SceneId(_hub_id("s-plain"))]


def test_a_busy_owner_is_not_reported_as_asked() -> None:
    setup = _Setup(_BusyLeg())

    result = setup.ender.end(_hub_id("owned"), _CALLER)

    assert isinstance(result, OpError)
    assert result.code == "provider_unavailable"
    assert result.retryable
    assert setup.rig.holds_content(_OWNER, "s-owned")


def test_a_send_that_fails_is_reported_as_a_fault() -> None:
    setup = _Setup(_BrokenLeg())

    result = setup.ender.end(_hub_id("owned"), _CALLER)

    assert isinstance(result, OpError)
    assert result.code == "fault"
    assert setup.rig.holds_content(_OWNER, "s-owned")


def test_a_busy_owner_can_be_asked_again() -> None:
    setup = _Setup(_BusyLeg())
    setup.ender.end(_hub_id("owned"), _CALLER)

    again = setup.ender.end(_hub_id("owned"), _CALLER)

    assert isinstance(again, OpError)
    assert again.code == "provider_unavailable"


def test_a_frame_shown_again_before_its_owner_was_found_gone_is_not_removed() -> None:
    setup = _Setup(Leg())
    frames = setup.rig.factory.display.frames

    def gone_after_a_reshow(_legs: OwnerLegs, _owner: ConnectionId) -> None:
        frames.remove_frame(_hub_id("owned"))
        setup.rig.show(
            _OWNER, "s-again", frame="owned", lifetime="owned", end_action="owner"
        )

    with patch.object(OwnerLegs, "of", gone_after_a_reshow):
        result = setup.ender.end(_hub_id("owned"), _CALLER)

    assert isinstance(result, OpError)
    assert result.code == "rejected"
    assert setup.rig.holds_content(_OWNER, "s-again")


def test_an_owner_that_left_before_it_was_asked_is_reported_as_removed() -> None:
    setup = _Setup(Leg())

    with patch.object(OwnerLegs, "of", return_value=None):
        result = setup.ender.end(_hub_id("owned"), _CALLER)

    assert result == FrameEndResult(frame_id=_hub_id("owned"), outcome="removed")
    assert not setup.rig.holds_content(_OWNER, "s-owned")
