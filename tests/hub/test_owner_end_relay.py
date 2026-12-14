"""OwnerEndRelay -- what became of an end request, and when the frame is freed.

``ask`` answers ``sent`` only when the request is on the owner's leg; every other
answer frees the frame so it can be asked again, and a frame shown again after
its owner left is not removed.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Self, final

import pytest

from punt_lux.hub.call_outcomes import ProviderBusyError
from punt_lux.hub.frame_end_outcome import FrameEndRelayed
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.owner_end_relay import OwnerEndRelay
from punt_lux.hub.owner_legs import OwnerLegs
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from tests.hub.owned_frame_rig import Leg, Rig, identity
from tests.rest._fakes import Recorder

if TYPE_CHECKING:
    from punt_lux.hub.client_calls import PendingCall

_OWNER = ConnectionId("agent-1")
_FRAME = ConnectionScopedId.compose(_OWNER, "owned")


@final
class _RaisingLeg(Leg):
    _error: BaseException

    def __new__(cls, error: BaseException) -> Self:
        self = super().__new__(cls)
        self._error = error
        return self

    def relay(
        self, service: str, operation: str, payload: dict[str, object]
    ) -> PendingCall:
        raise self._error


@final
class _Relay:
    rig: Rig
    relay: OwnerEndRelay
    request: FrameEndRelayed

    def __new__(cls, leg: Leg) -> Self:
        self = super().__new__(cls)
        self.rig = Rig(GracePeriod.default())
        self.rig.legs[_OWNER] = leg
        self.rig.factory.lifecycle.attach(_OWNER, identity("owner"), leg, UNOBSERVED)
        self.rig.show(_OWNER, "s-owned", frame="owned", end_action="owner")
        frames = self.rig.factory.display.frames
        clients = self.rig.factory.clients
        self.relay = OwnerEndRelay(OwnerLegs(clients), frames, Recorder())
        decided = frames.end_current(_FRAME)
        assert isinstance(decided, FrameEndRelayed)
        self.request = decided
        return self

    def asked_again(self) -> bool:
        """Return whether the frame may be asked again (its guard was freed)."""
        again = self.rig.factory.display.frames.end_current(_FRAME)
        return isinstance(again, FrameEndRelayed)


def test_a_request_on_the_leg_is_sent_and_keeps_the_frame_waiting() -> None:
    leg = Leg()
    relay = _Relay(leg)
    try:
        assert relay.relay.ask(relay.request) == "sent"
        assert not relay.asked_again()
    finally:
        leg.end_calls()  # resolve the pending call so its waiting thread ends


@pytest.mark.parametrize(
    ("error", "answer"),
    [(ProviderBusyError(), "busy"), (OSError("broken pipe"), "failed")],
)
def test_an_unsent_request_says_why_and_frees_the_frame(
    error: BaseException, answer: str
) -> None:
    relay = _Relay(_RaisingLeg(error))

    assert relay.relay.ask(relay.request) == answer
    assert relay.asked_again()


def test_a_programmer_error_propagates_and_still_frees_the_frame() -> None:
    relay = _Relay(_RaisingLeg(ProgrammerError("bug")))

    with pytest.raises(ProgrammerError):
        relay.relay.ask(relay.request)
    assert relay.asked_again()


def test_a_stale_request_that_fails_does_not_free_the_newer_showing() -> None:
    relay = _Relay(_RaisingLeg(OSError("broken pipe")))
    frames = relay.rig.factory.display.frames
    frames.remove_frame(_FRAME)
    relay.rig.show(_OWNER, "s-owned", frame="owned", end_action="owner")
    newer = frames.end_current(_FRAME)
    assert isinstance(newer, FrameEndRelayed)
    assert newer.generation != relay.request.generation

    assert relay.relay.ask(relay.request) == "failed"

    assert not relay.asked_again()


def test_a_wait_thread_that_cannot_start_frees_the_showing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    leg = Leg()
    relay = _Relay(leg)

    def cannot_start(self: threading.Thread) -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", cannot_start)
    try:
        answer = relay.relay.ask(relay.request)
        monkeypatch.undo()
        assert answer == "failed"
        assert relay.asked_again()
        assert not leg.holds_pending_calls()
    finally:
        leg.end_calls()
