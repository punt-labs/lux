"""Closing an agent's own window tells the agent once, through its inbox."""

from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING, Self, cast, final

import pytest

from punt_lux.hub.frame_end_outcome import FrameEndRelayed
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.inbox import bind_inbox, drop_session, inbox_depth_for, inbox_for
from punt_lux.hub.owner_end_relay import OwnerEndRelay
from punt_lux.hub.owner_legs import OwnerLegs
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.ports import HubPorts
from punt_lux.operations.pubsub import PubSubOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.observer import ObserverMessage
from punt_lux.wire.operations import OpError, Scope
from punt_lux.wire.operations.pubsub import BusEvent, Received
from punt_lux.wire.operations.recv_wait import RecvWait
from tests.hub.owned_frame_rig import Rig

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.hub.frame_end_outcome import FrameEndOutcome
    from punt_lux.operations.display_port import DisplayPort

_A = ConnectionId("notice-agent-a")
_B = ConnectionId("notice-agent-b")


@final
class _Marks:
    def mark_dirty(self, scene_id: SceneId) -> None:
        """Ignore scene marks."""

    def mark_menus(self) -> None:
        """Ignore menu marks."""


@final
class _Agents:
    """Two sessions with inboxes and no legs, in one store."""

    rig: Rig
    _bus: PubSubOperations

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.rig = Rig(GracePeriod.default())
        ports = HubPorts(
            element_factory=hub_element_factory,
            ensure_writer=lambda _connection, _host: None,
            bind_inbox=bind_inbox,
            inbox_depth=inbox_depth_for,
            display_port=cast("DisplayPort", object()),
        )
        self._bus = PubSubOperations(Hub(), self.rig.factory.lifecycle, ports)
        for owner in (_A, _B):
            self.rig.factory.lifecycle.arrive(owner, UNOBSERVED)
            inbox_for(owner)
        return self

    def show(self, owner: ConnectionId, *, end_action: str = "owner") -> None:
        shown = self.rig.show(owner, "s1", end_action=end_action)
        assert not isinstance(shown, OpError), shown

    def press_close(self, owner: ConnectionId) -> FrameEndOutcome:
        """Press the close button the Display drew on the live showing."""
        frames = self.rig.factory.display.frames
        frame = ConnectionScopedId.compose(owner, "board")
        scene = SceneId(ConnectionScopedId.compose(owner, "s1"))
        return frames.end_frame(frame, scene, frames.generation_of(frame))

    async def wait(self, owner: ConnectionId, seconds: float) -> BusEvent | None:
        received = await self._bus.receive(
            scope=Scope.in_process(owner), wait=RecvWait(seconds)
        )
        assert isinstance(received, Received), received
        return received.event

    def recv(self, owner: ConnectionId = _A) -> BusEvent | None:
        return asyncio.run(self.wait(owner, 0.0))

    def closed_event(self, owner: ConnectionId = _A) -> BusEvent:
        """The event a close of the showing now numbered in ``owner``'s frame gives."""
        frame = ConnectionScopedId.compose(owner, "board")
        generation = self.rig.factory.display.frames.generation_of(frame)
        return BusEvent(
            topic="lux.frame",
            payload={
                "frame_id": "board",
                "event": "closed",
                "generation": generation.model_dump(),
            },
        )


@pytest.fixture
def agents() -> Iterator[_Agents]:
    yield _Agents()
    drop_session(_A)
    drop_session(_B)


def test_close_is_returned_by_recv_with_no_subscription(agents: _Agents) -> None:
    agents.show(_A)
    agents.press_close(_A)

    assert agents.recv() == agents.closed_event()


def test_close_is_returned_only_once(agents: _Agents) -> None:
    agents.show(_A)
    agents.press_close(_A)
    agents.recv()

    assert agents.recv() is None


def test_the_end_stops_being_owed_once_recv_returns_it(agents: _Agents) -> None:
    agents.show(_A)
    agents.press_close(_A)
    frames = agents.rig.factory.display.frames
    assert len(frames.owed_ends(_A)) == 1

    agents.recv()

    assert frames.owed_ends(_A) == ()


def test_close_wakes_a_parked_recv(agents: _Agents) -> None:
    agents.show(_A)

    async def close_while_waiting() -> BusEvent | None:
        waiting = asyncio.create_task(agents.wait(_A, 5.0))
        while not inbox_for(_A).waiting():
            await asyncio.sleep(0.001)
        agents.press_close(_A)
        return await waiting

    assert asyncio.run(close_while_waiting()) == agents.closed_event()


def test_a_frame_shown_again_gives_no_notice_for_the_old_showing(
    agents: _Agents,
) -> None:
    agents.show(_A)
    agents.press_close(_A)
    agents.show(_A)

    assert agents.recv() is None


def test_closing_the_new_showing_gives_only_its_notice(agents: _Agents) -> None:
    agents.show(_A)
    agents.press_close(_A)
    agents.show(_A)
    agents.press_close(_A)

    assert agents.recv() == agents.closed_event()
    assert agents.recv() is None


def test_a_stale_notice_does_not_hide_the_event_behind_it(agents: _Agents) -> None:
    agents.show(_A)
    agents.press_close(_A)
    agents.show(_A)
    inbox_for(_A).put(ObserverMessage(topic="game", payload={"move": 4}))

    assert agents.recv() == BusEvent(topic="game", payload={"move": 4})


def test_a_frame_that_declares_nothing_is_closed_in_silence(agents: _Agents) -> None:
    agents.show(_A, end_action="hub_remove")
    agents.press_close(_A)

    assert not agents.rig.holds_content(_A, "s1")
    assert agents.recv() is None


def test_only_the_owner_of_a_same_named_frame_is_told(agents: _Agents) -> None:
    agents.show(_A)
    agents.show(_B)
    agents.press_close(_A)

    assert agents.recv(_B) is None
    assert agents.rig.holds_content(_B, "s1")
    assert agents.recv(_A) == agents.closed_event(_A)


def test_the_owners_own_frame_end_tells_it_too(agents: _Agents) -> None:
    agents.show(_A)

    agents.rig.factory.display.frames.end_current(
        ConnectionScopedId.compose(_A, "board")
    )

    assert agents.recv() == agents.closed_event()


def test_a_leg_lost_before_answering_leaves_the_notice_in_the_inbox(
    agents: _Agents,
) -> None:
    leg = agents.rig.connect(_A)
    agents.show(_A)
    asked = agents.press_close(_A)
    assert isinstance(asked, FrameEndRelayed)
    agents.rig.disconnect(_A, leg)
    assert agents.recv() is None
    factory = agents.rig.factory
    relay = OwnerEndRelay(OwnerLegs(factory.clients), factory.display.frames, _Marks())

    assert relay.ask(asked) == "owner_gone"

    assert agents.recv() == agents.closed_event()


def test_closing_while_the_agent_reads_and_its_inbox_drops_does_not_deadlock(
    agents: _Agents,
) -> None:
    # Close takes the store lock and then the inbox locks; a read takes them one
    # at a time. Running both against a drop exercises every order in use.
    finished: list[str] = []

    def close_repeatedly() -> None:
        for _ in range(200):
            inbox_for(_A)
            # Refused when the other thread dropped the inbox first; either way
            # the locks were taken.
            agents.rig.show(_A, "s1", end_action="owner")
            agents.press_close(_A)
        finished.append("close")

    def read_and_drop_repeatedly() -> None:
        for turn in range(200):
            inbox_for(_A)
            agents.recv()
            if turn % 10 == 0:
                with agents.rig.factory.lifecycle.exclusive():
                    drop_session(_A)
        finished.append("read")

    workers = [
        threading.Thread(target=work, daemon=True)
        for work in (close_repeatedly, read_and_drop_repeatedly)
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=30.0)

    assert sorted(finished) == ["close", "read"]
