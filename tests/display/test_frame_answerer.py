"""FrameAnswerer answers each numbered frame: accept it, or reject it with a reason."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.display.client_host_port import ClientHost
from punt_lux.display.client_sender import ClientSender
from punt_lux.display.frame_answerer import FrameAnswerer
from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
from punt_lux.wire.model import (
    AcceptedMessage,
    ConnectMessage,
    FrameReader,
    Message,
    PingMessage,
    RejectedMessage,
)
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from punt_lux.wire.model.numbered_frames import (
    Numbered,
    NumberedFrames,
    Oversize,
    Undecodable,
)

if TYPE_CHECKING:
    import socket


@final
class _Rig:
    """Records what the answerer sent and whom it removed."""

    replies: list[Message]
    removed: list[object]
    errors: list[str]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.replies = []
        self.removed = []
        self.errors = []
        return self

    def reply_to_client(self, _sock: object, msg: Message) -> None:
        self.replies.append(msg)

    def remove_client(self, sock: object) -> None:
        self.removed.append(sock)

    def on_error(self, _sev: str, msg: str, _ctx: str) -> None:
        self.errors.append(msg)


class _Sock:
    def fileno(self) -> int:
        return 7


def _sock() -> socket.socket:
    return cast("socket.socket", _Sock())


def _answerer(rig: _Rig) -> FrameAnswerer:
    return FrameAnswerer(
        sender=cast("ClientSender", rig),
        host=cast("ClientHost", rig),
        callbacks=SocketListenerCallbacks(
            on_message=lambda _s, _m: None,
            on_client_disconnected=lambda _fd: None,
            on_error=rig.on_error,
        ),
    )


def _frames() -> NumberedFrames:
    return NumberedFrames(FrameReader(), CLIENT_VOCABULARY)


def test_an_in_order_frame_is_accepted_and_handed_back() -> None:
    rig, ping = _Rig(), PingMessage(ts=1.0)

    got = _answerer(rig).answer(
        _sock(),
        _frames(),
        Numbered(1, ping),
    )

    assert got == ping
    assert rig.replies == [AcceptedMessage(seq=1)]


def test_a_frame_out_of_order_is_rejected_and_ends_the_client() -> None:
    rig = _Rig()

    got = _answerer(rig).answer(
        _sock(),
        _frames(),
        Numbered(5, PingMessage(ts=1.0)),
    )

    assert got is None
    assert rig.replies == [RejectedMessage(seq=5, reason="out_of_order")]
    assert len(rig.removed) == 1


def test_a_connect_for_another_protocol_is_rejected_and_ends_the_client() -> None:
    rig = _Rig()
    connect = ConnectMessage(
        name="hub", kind="hub", hub_id="test.invalid\x1f0", protocol="0.8"
    )

    got = _answerer(rig).answer(
        _sock(),
        _frames(),
        Numbered(1, connect),
    )

    assert got is None
    assert rig.replies == [RejectedMessage(seq=1, reason="protocol_version")]
    assert len(rig.removed) == 1


def test_an_undecodable_frame_is_rejected_and_the_client_kept() -> None:
    rig = _Rig()

    got = _answerer(rig).answer(
        _sock(),
        _frames(),
        Undecodable(seq=1, detail="bad body"),
    )

    assert got is None
    assert rig.replies == [RejectedMessage(seq=1, reason="undecodable")]
    assert rig.removed == []
    assert rig.errors == ["bad body"]


def test_an_oversize_frame_being_discarded_keeps_the_client() -> None:
    rig = _Rig()

    _answerer(rig).answer(
        _sock(),
        _frames(),
        Oversize(seq=1, length=10**9, discarding=True),
    )

    assert rig.replies == [RejectedMessage(seq=1, reason="too_large")]
    assert rig.removed == []


def test_an_oversize_frame_not_discarded_ends_the_client() -> None:
    rig = _Rig()

    _answerer(rig).answer(
        _sock(),
        _frames(),
        Oversize(seq=1, length=10**9, discarding=False),
    )

    assert rig.replies == [RejectedMessage(seq=1, reason="too_large")]
    assert len(rig.removed) == 1
