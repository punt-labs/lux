"""An accept means a frame was read and decoded: the display sends it at once.

The display answers every numbered frame from the Hub the moment it is read and
decoded, before it handles the message and whatever the message is. The accept says
nothing about the scene: it does not wait for an install, a swap or visibility. A
frame out of order, too large or undecodable is rejected with its reason instead.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.wire.model import (
    AcceptedMessage,
    PingMessage,
    RejectedMessage,
    SceneMessage,
    TextElement,
    encode_message,
)
from tests.display.test_reply_discipline import _hub_client, _Peer

if TYPE_CHECKING:
    import pytest


def _scene(scene_id: str, frame_id: str | None = None) -> SceneMessage:
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"{scene_id}-t", content="x")],
        frame_id=frame_id or scene_id,
    )


def _accepted(peer: _Peer) -> list[int]:
    return [r.seq for r in peer.replies() if isinstance(r, AcceptedMessage)]


def _rejected(peer: _Peer) -> list[RejectedMessage]:
    return [r for r in peer.replies() if isinstance(r, RejectedMessage)]


class TestAFrameIsAcceptedOnRead:
    def test_a_scene_is_accepted_without_a_swap(self) -> None:
        loop, peer, sock = _hub_client()
        peer.feed(_scene("a"))

        loop._socket_listener._reader.read(sock)

        assert _accepted(peer) == [1]

    def test_every_frame_is_accepted_in_the_order_received(self) -> None:
        loop, peer, sock = _hub_client()
        peer.feed(*(_scene(s) for s in ("a", "b", "a", "c")))

        loop._socket_listener._reader.read(sock)

        assert _accepted(peer) == [1, 2, 3, 4]

    def test_a_scene_in_a_docked_frame_is_accepted_all_the_same(self) -> None:
        loop, peer, sock = _hub_client()
        peer.feed(_scene("a", "f1"))
        loop._socket_listener._reader.read(sock)
        loop._scenes.minimize("f1")
        peer.feed(_scene("b", "f1"), first_seq=2)

        loop._socket_listener._reader.read(sock)

        assert _accepted(peer) == [1, 2]

    def test_the_swap_sends_nothing_more(self) -> None:
        loop, peer, sock = _hub_client()
        peer.feed(_scene("a"))
        loop._socket_listener._reader.read(sock)

        loop._turn.after_swap()

        assert _accepted(peer) == [1]


class TestARejection:
    def test_a_frame_out_of_order_is_rejected_and_the_connection_ends(self) -> None:
        loop, peer, sock = _hub_client()
        peer.feed(_scene("a"), first_seq=5)

        loop._socket_listener._reader.read(sock)

        assert [r.reason for r in _rejected(peer)] == ["out_of_order"]
        assert _rejected(peer)[0].seq == 5
        assert peer.closed
        assert sock not in loop._socket_listener.clients

    def test_a_frame_that_cannot_be_decoded_is_rejected_and_the_connection_stays(
        self,
    ) -> None:
        loop, peer, sock = _hub_client()
        bad = encode_message(PingMessage(ts=1.0), 1).replace(b"ping", b"zzzz")
        peer._inbound.extend(bad)
        peer.feed(_scene("a"), first_seq=2)

        loop._socket_listener._reader.read(sock)

        assert [r.reason for r in _rejected(peer)] == ["undecodable"]
        assert _accepted(peer) == [2]
        assert not peer.closed


def test_accepting_logs_nothing_however_many_frames(
    caplog: pytest.LogCaptureFixture,
) -> None:
    loop, peer, sock = _hub_client()
    peer.feed(*(_scene(s) for s in ("a", "b", "c")))

    with caplog.at_level(logging.INFO):
        caplog.clear()
        loop._socket_listener._reader.read(sock)

    assert caplog.records == []
