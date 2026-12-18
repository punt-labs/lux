"""The display answers every request once, in order, or ends the connection.

The Hub matches an accept, a pong and a query response to its request by position and
order, with no request id. That holds only if the display never drops a reply on a
connection it keeps: a reply it cannot send before its deadline ends the
connection, and the Hub redials. These tests pin that discipline for every reply
the render loop makes, for a Hub that reads (every request answered once, in order)
and for one that does not (the connection is severed, not skipped).
"""

from __future__ import annotations

import dataclasses
import errno
from types import SimpleNamespace
from typing import TYPE_CHECKING, Self, cast, final

import pytest

from punt_lux.display import RenderLoop
from punt_lux.wire.model import (
    AcceptedMessage,
    FrameReader,
    IntrospectRequest,
    ListScenesRequest,
    PingMessage,
    PongMessage,
    QueryRequest,
    QueryResponse,
    ReadyMessage,
    RemoteEventHandlerInvocation,
    SceneMessage,
    TextElement,
    encode_message,
)
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY

if TYPE_CHECKING:
    import socket

    from punt_lux.wire.model import Message

_FD = 4711
_SCREENSHOT = QueryRequest(method="screenshot")


@final
class _Peer:
    """A client socket that takes every byte, or would block on every send."""

    sent: bytearray
    closed: bool
    _blocked: bool
    _inbound: bytearray

    def __new__(cls, *, blocked: bool = False) -> Self:
        self = super().__new__(cls)
        self.sent = bytearray()
        self.closed = False
        self._blocked = blocked
        self._inbound = bytearray()
        return self

    def feed(self, *messages: Message, first_seq: int = 1) -> None:
        """Queue numbered frames from the Hub for the display to read."""
        for seq, message in enumerate(messages, start=first_seq):
            self._inbound.extend(encode_message(message, seq))

    def recv(self, count: int) -> bytes:
        """Hand the display what the Hub queued, as a socket would."""
        taken, self._inbound = self._inbound[:count], self._inbound[count:]
        return bytes(taken)

    def send(self, data: memoryview) -> int:
        if self._blocked:
            raise BlockingIOError(errno.EAGAIN, "resource temporarily unavailable")
        self.sent.extend(bytes(data))
        return len(data)

    def block(self) -> None:
        """From now on every send would block: the Hub has stopped reading."""
        self._blocked = True

    def unblock(self) -> None:
        """The Hub reads again."""
        self._blocked = False

    def setblocking(self, flag: bool) -> None:
        """Accept the non-blocking mode the listener puts every client in."""

    def fileno(self) -> int:
        return _FD

    def close(self) -> None:
        self.closed = True

    def replies(self) -> list[Message]:
        """Everything the display wrote to this client, decoded in order."""
        reader = FrameReader()
        reader.feed(bytes(self.sent))
        return reader.drain_typed(DISPLAY_VOCABULARY)


def _hub_client(*, blocked: bool = False) -> tuple[RenderLoop, _Peer, socket.socket]:
    loop = RenderLoop("/tmp/test-lux-replies.sock")
    peer = _Peer(blocked=blocked)
    sock = cast("socket.socket", peer)
    listener = loop._socket_listener
    listener.clients.append(sock)
    listener._registry.register_connection(_FD, sock)
    listener.register_client_identity(_FD, kind="hub", name="hub", connect_time=0.0)
    return loop, peer, sock


def _never_writable(
    _r: list[object], _w: list[object], _x: list[object], _t: float
) -> tuple[list[object], list[object], list[object]]:
    return ([], [], [])


def _scene(scene_id: str) -> SceneMessage:
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"{scene_id}-t", content="x")],
        frame_id=scene_id,
    )


class TestAHubThatReads:
    def test_every_frame_is_accepted_once_in_the_order_it_was_sent(self) -> None:
        loop, peer, sock = _hub_client()
        peer.feed(
            *(_scene(scene_id) for scene_id in ("a", "b", "a", "c")),
            PingMessage(ts=1.0),
        )

        loop._socket_listener._reader.read(sock)

        accepted = [r.seq for r in peer.replies() if isinstance(r, AcceptedMessage)]
        assert accepted == [1, 2, 3, 4, 5]

    def test_a_frame_is_accepted_before_the_reply_it_elicits(self) -> None:
        loop, peer, sock = _hub_client()
        peer.feed(PingMessage(ts=1.5))

        loop._socket_listener._reader.read(sock)

        assert [type(r) for r in peer.replies()] == [AcceptedMessage, PongMessage]

    def test_every_ping_is_answered_by_one_pong_echoing_its_ts(self) -> None:
        loop, peer, sock = _hub_client()

        loop._handle_message(sock, PingMessage(ts=1.5))
        loop._handle_message(sock, PingMessage(ts=2.5))

        pongs = [r.ts for r in peer.replies() if isinstance(r, PongMessage)]
        assert pongs == [1.5, 2.5]

    def test_every_query_is_answered_by_one_response(self) -> None:
        loop, peer, sock = _hub_client()

        loop._handle_message(sock, QueryRequest(method="list_scenes"))
        loop._handle_message(sock, QueryRequest(method="list_scenes"))

        responses = [r for r in peer.replies() if isinstance(r, QueryResponse)]
        assert len(responses) == 2

    def test_a_ready_message_reaches_a_client_that_reads(self) -> None:
        loop = RenderLoop("/tmp/test-lux-replies.sock")
        peer = _Peer()

        loop._socket_listener.promote_connection(cast("socket.socket", peer))

        assert peer.replies() == [ReadyMessage()]

    def test_a_scene_from_a_client_that_is_not_a_hub_is_accepted_but_not_installed(
        self,
    ) -> None:
        # Accepted says only that the frame was read and decoded; the content gate
        # still refuses the scene of a client that is not a Hub.
        loop, peer, sock = _hub_client()
        loop._socket_listener.register_client_identity(
            _FD, kind="test", name="probe", connect_time=0.0
        )
        peer.feed(_scene("refused"))

        loop._socket_listener._reader.read(sock)

        assert [r.seq for r in peer.replies() if isinstance(r, AcceptedMessage)] == [1]
        assert "refused" not in loop._scenes.scene_ids()


class TestAScreenshotIsNeverOverwritten:
    def test_a_second_request_while_one_waits_for_the_swap_is_answered_with_an_error(
        self,
    ) -> None:
        loop, peer, sock = _hub_client()
        loop._handle_message(sock, _SCREENSHOT)

        loop._handle_message(sock, _SCREENSHOT)

        answered = [r for r in peer.replies() if isinstance(r, QueryResponse)]
        assert len(answered) == 1, "the superseded request is answered at once"
        assert answered[0].error is not None

    def test_the_first_request_is_still_answered_after_the_swap(self) -> None:
        loop, peer, sock = _hub_client()
        loop._handle_message(sock, _SCREENSHOT)
        loop._handle_message(sock, _SCREENSHOT)

        loop._turn.before_swap()
        loop._turn.after_swap()

        answered = [r for r in peer.replies() if isinstance(r, QueryResponse)]
        assert len(answered) == 2, "one reply per request, none dropped"


class TestAHubThatDoesNotRead:
    @pytest.fixture(autouse=True)
    def _full_buffer(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "punt_lux.kernel.bounded_send.select",
            SimpleNamespace(select=_never_writable),
        )

    def test_an_accept_that_cannot_be_sent_severs_the_connection(self) -> None:
        loop, peer, sock = _hub_client(blocked=True)
        peer.feed(_scene("a"))

        loop._socket_listener._reader.read(sock)

        assert peer.closed
        assert sock not in loop._socket_listener.clients

    def test_a_pong_that_cannot_be_sent_severs_the_connection(self) -> None:
        loop, peer, sock = _hub_client(blocked=True)

        loop._handle_message(sock, PingMessage(ts=1.0))

        assert peer.closed
        assert sock not in loop._socket_listener.clients

    def test_a_query_response_that_cannot_be_sent_severs_the_connection(self) -> None:
        loop, peer, sock = _hub_client(blocked=True)

        loop._handle_message(sock, QueryRequest(method="list_scenes"))

        assert peer.closed
        assert sock not in loop._socket_listener.clients

    def test_an_introspect_response_that_cannot_be_sent_severs_the_connection(
        self,
    ) -> None:
        loop, peer, sock = _hub_client(blocked=True)

        loop._handle_message(sock, IntrospectRequest(scene_id="none"))

        assert peer.closed
        assert sock not in loop._socket_listener.clients

    def test_a_list_scenes_response_that_cannot_be_sent_severs_the_connection(
        self,
    ) -> None:
        loop, peer, sock = _hub_client(blocked=True)

        loop._handle_message(sock, ListScenesRequest())

        assert peer.closed
        assert sock not in loop._socket_listener.clients

    def test_a_screenshot_response_that_cannot_be_sent_severs_the_connection(
        self,
    ) -> None:
        loop, peer, sock = _hub_client(blocked=True)
        loop._handle_message(sock, _SCREENSHOT)

        loop._turn.before_swap()
        loop._turn.after_swap()

        assert peer.closed
        assert sock not in loop._socket_listener.clients

    def test_a_ready_message_that_cannot_be_sent_severs_the_new_connection(
        self,
    ) -> None:
        loop = RenderLoop("/tmp/test-lux-replies.sock")
        peer = _Peer(blocked=True)
        sock = cast("socket.socket", peer)

        loop._socket_listener.promote_connection(sock)

        assert peer.closed, "a greeting the dialer never gets must not leave it waiting"
        assert sock not in loop._socket_listener.clients

    def test_n_scenes_into_a_full_buffer_never_leave_a_connection_with_a_gap(
        self,
    ) -> None:
        loop, peer, sock = _hub_client(blocked=True)
        peer.feed(*(_scene(f"s{i}") for i in range(5)))

        loop._socket_listener._reader.read(sock)

        # Either every accept arrived (none did: nothing was writable), or the
        # connection ended; a live connection with a missing accept is the defect.
        assert peer.replies() == []
        assert peer.closed


class TestADeferredEventIsNotAReply:
    def test_an_interaction_a_blocked_hub_cannot_take_is_held_for_retry_not_severed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        loop, peer, sock = _hub_client()
        loop._handle_message(sock, _scene("owned"))
        peer.block()
        monkeypatch.setattr(
            "punt_lux.kernel.bounded_send.select",
            SimpleNamespace(select=_never_writable),
        )
        event = RemoteEventHandlerInvocation(
            element_id="b",
            action="click",
            scene_id="owned",
            hub_token=HubId.stub().wire_token,
        )

        removed, dropped = loop._interaction_delivery.deliver([event])

        assert (removed, dropped) == ((), ())  # held in the buffer, retried next frame
        assert not peer.closed
        assert sock in loop._socket_listener.clients

        peer.unblock()
        removed, dropped = loop._interaction_delivery.deliver([event])

        assert (removed, dropped) == ((event,), ())  # sent: out of the buffer
        delivered = [
            r for r in peer.replies() if isinstance(r, RemoteEventHandlerInvocation)
        ]
        # ``hub_token`` is a Display-local routing hint and never crosses the wire
        on_wire = dataclasses.replace(event, hub_token=None)
        assert delivered == [on_wire]  # exactly once

        removed, _ = loop._interaction_delivery.deliver([])
        assert [r for r in peer.replies() if r == on_wire] == [on_wire]
