"""FrameAnswerer -- answers each numbered frame a client sent: accept or reject.

The display answers a frame the moment it has been read and decoded, before it is
handled. A frame that cannot be decoded, or an oversize frame from an identified
Hub, is rejected and the connection stays; a frame out of order, for another protocol
version, or oversize from any other peer is rejected and the connection ends.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model import (
    PROTOCOL_VERSION,
    AcceptedMessage,
    ConnectMessage,
    RejectedMessage,
)
from punt_lux.wire.model.numbered_frames import Numbered, Oversize, Undecodable

if TYPE_CHECKING:
    import socket

    from punt_lux.display.client_host_port import ClientHost
    from punt_lux.display.client_sender import ClientSender
    from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
    from punt_lux.wire.model import Message
    from punt_lux.wire.model.messages.acceptance import RejectReason
    from punt_lux.wire.model.numbered_frames import Arrival, NumberedFrames

logger = logging.getLogger(__name__)

__all__ = ["FrameAnswerer"]


@final
class FrameAnswerer:
    """Answers one arrival at a time; hands back the message that may be dispatched."""

    _sender: ClientSender
    _host: ClientHost
    _callbacks: SocketListenerCallbacks
    __slots__ = ("_callbacks", "_host", "_sender")

    def __new__(
        cls,
        *,
        sender: ClientSender,
        host: ClientHost,
        callbacks: SocketListenerCallbacks,
    ) -> Self:
        self = super().__new__(cls)
        self._sender = sender
        self._host = host
        self._callbacks = callbacks
        return self

    def answer(
        self, sock: socket.socket, frames: NumberedFrames, arrival: Arrival
    ) -> Message | None:
        """Answer ``arrival``; its message when it is to be handled, else ``None``.

        The client may be gone afterwards (a rejection that ends the connection, or
        an answer that could not be sent): the caller asks the host.
        """
        match arrival:
            case Numbered(seq=seq, message=msg):
                if not self._admitted(sock, frames, seq, msg):
                    return None
                self._sender.reply_to_client(
                    sock, AcceptedMessage(seq=frames.expected - 1)
                )
                return msg
            case Undecodable(seq=seq, detail=detail):
                self._callbacks.on_error("error", detail, "message_parse")
                logger.error(
                    "Undecodable frame %d from fd %s: %s", seq, sock.fileno(), detail
                )
                self._reject(sock, seq, "undecodable")
            case Oversize(seq=seq, length=length, discarding=discarding):
                logger.warning(
                    "Oversize frame %d (%d bytes) from fd %s",
                    seq,
                    length,
                    sock.fileno(),
                )
                self._reject(sock, seq, "too_large")
                if not discarding:
                    self._host.remove_client(sock)
        return None

    def _admitted(
        self, sock: socket.socket, frames: NumberedFrames, seq: int | None, msg: object
    ) -> bool:
        """Count the frame; if it is for another protocol or out of order, end it."""
        if isinstance(msg, ConnectMessage) and msg.protocol != PROTOCOL_VERSION:
            logger.error(
                "fd %s speaks protocol %r, this display speaks %s",
                sock.fileno(),
                msg.protocol,
                PROTOCOL_VERSION,
            )
            return self._refused(sock, frames.expected, "protocol_version")
        if not frames.admit(seq):
            logger.error(
                "frame out of order from fd %s: got %r, expected %d",
                sock.fileno(),
                seq,
                frames.expected,
            )
            return self._refused(
                sock, frames.expected if seq is None else seq, "out_of_order"
            )
        return True

    def _refused(self, sock: socket.socket, seq: int, reason: RejectReason) -> bool:
        """Reject a frame and end its connection; always ``False``."""
        self._reject(sock, seq, reason)
        self._host.remove_client(sock)
        return False

    def _reject(self, sock: socket.socket, seq: int, reason: RejectReason) -> None:
        self._sender.reply_to_client(sock, RejectedMessage(seq=seq, reason=reason))
