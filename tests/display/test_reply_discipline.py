"""The display answers every request once, in order, or ends the connection.

The Hub matches an accept, a pong and a query response to its request by position and
order, with no request id. That holds only if the display never drops a reply on a
connection it keeps. These tests drive a real connection thread over a real socket,
with a render loop answering the questions only it can, and pin that discipline for
every reply: for a Hub that reads, every request is answered once, in order. The
other half -- a reply that cannot be sent before its deadline ends the connection, and
the Hub redials -- is pinned where the bytes are written, in
``tests/display/connection/test_client_writer.py`` and ``test_client_connection.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.wire.model import (
    AcceptedMessage,
    ConnectMessage,
    PingMessage,
    PongMessage,
    QueryRequest,
    QueryResponse,
    ReadyMessage,
    RemoteEventHandlerInvocation,
    SceneMessage,
    TextElement,
)
from punt_lux.wire.model.identity import HubId
from tests.display.rendered_display import RenderedDisplay

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.wire.model import Message

_SCREENSHOT = QueryRequest(method="screenshot")
_STUB = HubId.stub().wire_token
_WAIT_SECONDS = 3.0
_QUIET_SECONDS = 0.3


@pytest.fixture
def display() -> Iterator[RenderedDisplay]:
    with RenderedDisplay() as shown:
        yield shown


def _scene(scene_id: str) -> SceneMessage:
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"{scene_id}-t", content="x")],
        frame_id=scene_id,
    )


def _count(kind: type[Message]) -> Callable[[int], Callable[[list[Message]], bool]]:
    def of(count: int) -> Callable[[list[Message]], bool]:
        return lambda got: sum(isinstance(m, kind) for m in got) >= count

    return of


class TestAHubThatReads:
    def test_every_frame_is_accepted_once_in_the_order_it_was_sent(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        for scene_id in ("a", "b", "a", "c"):
            peer.send(_scene(scene_id))
        peer.send(PingMessage(ts=1.0))

        got = display.collect(peer, _count(PongMessage)(1))

        accepted = [m.seq for m in got if isinstance(m, AcceptedMessage)]
        assert accepted == [2, 3, 4, 5, 6]  # the Connect was accepted as seq 1

    def test_a_frame_is_accepted_before_the_reply_it_elicits(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        peer.send(PingMessage(ts=1.5))

        got = display.collect(peer, _count(PongMessage)(1))

        assert [type(m) for m in got] == [AcceptedMessage, PongMessage]

    def test_every_ping_is_answered_by_one_pong_echoing_its_ts(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        peer.send(PingMessage(ts=1.5))
        peer.send(PingMessage(ts=2.5))

        got = display.collect(peer, _count(PongMessage)(2))

        assert [m.ts for m in got if isinstance(m, PongMessage)] == [1.5, 2.5]

    def test_every_query_is_answered_by_one_response(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        peer.send(QueryRequest(method="list_scenes"))
        peer.send(QueryRequest(method="list_scenes"))

        got = display.collect(peer, _count(QueryResponse)(2))
        extra = display.settle(peer)  # nothing more may follow

        responses = [m for m in got + extra if isinstance(m, QueryResponse)]
        assert len(responses) == 2

    def test_a_ready_message_reaches_a_client_that_reads(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.served.dial()

        assert isinstance(peer.receive_any(), ReadyMessage)

    def test_a_scene_from_a_client_that_is_not_a_hub_is_refused_and_not_installed(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.served.dial()
        assert isinstance(peer.receive_any(), ReadyMessage)
        peer.send(ConnectMessage(name="probe", kind="test", hub_id=_STUB))
        peer.send(_scene("refused"))

        display.settle(peer)

        assert peer.is_closed_by_display(1.0)
        assert "refused" not in display.loop._scenes.scene_ids()


class TestAScreenshotIsNeverOverwritten:
    def test_a_second_request_while_one_waits_for_the_swap_is_answered_with_an_error(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        peer.send(_SCREENSHOT)
        peer.send(_SCREENSHOT)

        got = display.collect(peer, _count(QueryResponse)(1))

        answered = [m for m in got if isinstance(m, QueryResponse)]
        assert len(answered) == 1, "the superseded request is answered at once"
        assert answered[0].error is not None

    def test_the_first_request_is_still_answered_after_the_swap(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        peer.send(_SCREENSHOT)
        peer.send(_SCREENSHOT)
        display.collect(peer, _count(QueryResponse)(1))

        display.swap()
        got = display.collect(peer, _count(QueryResponse)(1))

        assert len([m for m in got if isinstance(m, QueryResponse)]) == 1, (
            "one reply per request, none dropped"
        )


class TestAnInteractionIsNotAReply:
    def test_an_interaction_reaches_its_hub_exactly_once(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        display.settle(peer)  # the connection is settled
        event = RemoteEventHandlerInvocation(
            element_id="b", action="click", scene_id="owned", hub_token=_STUB
        )
        display.loop._outbox._queue.append(event)

        display.loop._outbox.flush()
        got = display.collect(peer, _count(RemoteEventHandlerInvocation)(1))
        display.frame()  # the report of the send comes back; nothing is resent
        got += display.settle(peer)

        delivered = [m for m in got if isinstance(m, RemoteEventHandlerInvocation)]
        # ``hub_token`` is a Display-local routing hint and never crosses the wire
        assert [(m.element_id, m.hub_token) for m in delivered] == [("b", None)]
        assert display.loop._outbox._pending.is_empty
