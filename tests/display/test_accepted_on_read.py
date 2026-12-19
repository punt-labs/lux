"""An accept means a frame was read and decoded: the display sends it at once.

The display answers every numbered frame from the Hub the moment it is read and
decoded, before it handles the message and whatever the message is. The accept says
nothing about the scene: it does not wait for an install, a swap or visibility. A
frame out of order, too large or undecodable is rejected with its reason instead.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from punt_lux.wire.model import (
    AcceptedMessage,
    PingMessage,
    RejectedMessage,
    SceneMessage,
    TextElement,
    encode_message,
    send_message,
)
from tests.display.rendered_display import RenderedDisplay

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.wire.model import Message
    from tests.display.connection.connection_harness import Peer


@pytest.fixture
def display() -> Iterator[RenderedDisplay]:
    with RenderedDisplay() as shown:
        yield shown


def _scene(scene_id: str, frame_id: str | None = None) -> SceneMessage:
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"{scene_id}-t", content="x")],
        frame_id=frame_id or scene_id,
    )


def _accepted(got: list[Message]) -> list[int]:
    return [m.seq for m in got if isinstance(m, AcceptedMessage)]


def _rejected(got: list[Message]) -> list[RejectedMessage]:
    return [m for m in got if isinstance(m, RejectedMessage)]


def _frames_accepted(display: RenderedDisplay, peer: Peer, count: int) -> list[Message]:
    """Read until ``count`` accepts or rejections have come, then a quiet window."""
    got = display.collect(
        peer, lambda g: len(_accepted(g)) + len(_rejected(g)) >= count
    )
    return got + display.settle(peer)


class TestAFrameIsAcceptedOnRead:
    def test_a_scene_is_accepted_without_a_swap(self, display: RenderedDisplay) -> None:
        peer = display.hub()
        peer.send(_scene("a"))

        assert _accepted(_frames_accepted(display, peer, 1)) == [2]

    def test_every_frame_is_accepted_in_the_order_received(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        for scene_id in ("a", "b", "a", "c"):
            peer.send(_scene(scene_id))

        assert _accepted(_frames_accepted(display, peer, 4)) == [2, 3, 4, 5]

    def test_a_scene_in_a_docked_frame_is_accepted_all_the_same(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        peer.send(_scene("a", "f1"))
        first = _frames_accepted(display, peer, 1)
        display.loop._scenes.minimize("f1")
        peer.send(_scene("b", "f1"))

        second = _frames_accepted(display, peer, 1)

        assert _accepted(first + second) == [2, 3]

    def test_the_swap_sends_nothing_more(self, display: RenderedDisplay) -> None:
        peer = display.hub()
        peer.send(_scene("a"))
        first = _frames_accepted(display, peer, 1)

        display.swap()

        assert _accepted(first + display.settle(peer)) == [2]


class TestARejection:
    def test_a_frame_out_of_order_is_rejected_and_the_connection_ends(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        send_message(peer.socket, _scene("a"), 5)

        got = _frames_accepted(display, peer, 1)

        assert [r.reason for r in _rejected(got)] == ["out_of_order"]
        assert _rejected(got)[0].seq == 5
        assert peer.is_closed_by_display(1.0)

    def test_a_frame_that_cannot_be_decoded_is_rejected_and_the_connection_stays(
        self, display: RenderedDisplay
    ) -> None:
        peer = display.hub()
        bad = encode_message(PingMessage(ts=1.0), 2).replace(b"ping", b"zzzz")
        peer.socket.sendall(bad)
        send_message(peer.socket, _scene("a"), 3)

        got = _frames_accepted(display, peer, 2)

        assert [r.reason for r in _rejected(got)] == ["undecodable"]
        assert _accepted(got) == [3]
        assert not peer.is_closed_by_display(0.3)


def test_accepting_logs_nothing_however_many_frames(
    display: RenderedDisplay, caplog: pytest.LogCaptureFixture
) -> None:
    peer = display.hub()
    for scene_id in ("a", "b", "c"):
        peer.send(_scene(scene_id))

    display.settle(peer)  # the Connect's own record is made after its accept
    with caplog.at_level(logging.INFO):
        caplog.clear()
        _frames_accepted(display, peer, 3)

    assert caplog.records == []
