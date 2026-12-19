"""FrameAcceptance -- answers each numbered frame a client sent: accept or reject."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model import (
    PROTOCOL_VERSION,
    AcceptedMessage,
    ConnectMessage,
    FrameReader,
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
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.wire.model import Message
    from punt_lux.wire.model.messages.acceptance import RejectReason
    from punt_lux.wire.model.numbered_frames import Arrival

logger = logging.getLogger(__name__)

__all__ = ["Acceptance", "FrameAcceptance"]


@final
@dataclass(frozen=True, slots=True)
class Acceptance:
    """What one read of a client's stream decided.

    ``answers`` go back to the client first, in order; ``messages`` are the
    frames that may be handled; ``end`` says why the connection must end once
    they have been (``None``: it stays).
    """

    answers: tuple[Message, ...]
    messages: tuple[Message, ...]
    end: str | None


@final
class FrameAcceptance:
    """Reads one client's numbered stream and answers every frame as it is read.

    A frame is accepted the moment it has been read and decoded, before it is
    handled. A frame that cannot be decoded, or an oversize frame from an
    identified Hub, is rejected and the connection stays; a frame out of order,
    for another protocol version, or oversize from any other peer is rejected
    and the connection ends.
    """

    _frames: NumberedFrames
    _is_hub: Callable[[], bool]
    _record_error: ErrorRecorder
    __slots__ = ("_frames", "_is_hub", "_record_error")

    def __new__(
        cls,
        reader: FrameReader,
        *,
        is_hub: Callable[[], bool],
        record_error: ErrorRecorder,
    ) -> Self:
        self = super().__new__(cls)
        self._frames = NumberedFrames(reader, CLIENT_VOCABULARY)
        self._is_hub = is_hub
        self._record_error = record_error
        return self

    def read(self) -> Acceptance:
        """Answer every frame the reader's buffer now completes."""
        answers: list[Message] = []
        messages: list[Message] = []
        end: str | None = None
        for arrival in self._frames.arrivals(self._is_hub):
            end = self._answer(arrival, answers, messages)
            if end is not None:
                break
        return Acceptance(tuple(answers), tuple(messages), end)

    def _answer(
        self, arrival: Arrival, answers: list[Message], messages: list[Message]
    ) -> str | None:
        """Answer ``arrival``; return why the connection must end, if it must."""
        match arrival:
            case Numbered(seq=seq, message=msg):
                refusal = self._refusal(seq, msg)
                if refusal is not None:
                    reason, number = refusal
                    answers.append(RejectedMessage(seq=number, reason=reason))
                    return reason
                answers.append(AcceptedMessage(seq=self._frames.expected - 1))
                messages.append(msg)
            case Undecodable(seq=seq, detail=detail):
                self._record_error("error", detail, "message_parse")
                logger.error("undecodable frame %d: %s", seq, detail)
                answers.append(RejectedMessage(seq=seq, reason="undecodable"))
            case Oversize(seq=seq, length=length, discarding=discarding):
                logger.warning("oversize frame %d (%d bytes)", seq, length)
                answers.append(RejectedMessage(seq=seq, reason="too_large"))
                if not discarding:
                    return "too_large"
        return None

    def _refusal(
        self, seq: int | None, message: Message
    ) -> tuple[RejectReason, int] | None:
        """Count the frame; if it is for another protocol or out of order, why."""
        expected = self._frames.expected
        if isinstance(message, ConnectMessage) and message.protocol != PROTOCOL_VERSION:
            logger.error(
                "a client speaks protocol %r, this display speaks %s",
                message.protocol,
                PROTOCOL_VERSION,
            )
            return "protocol_version", expected
        if not self._frames.admit(seq):
            logger.error("frame out of order: got %r, expected %d", seq, expected)
            return "out_of_order", expected if seq is None else seq
        return None
