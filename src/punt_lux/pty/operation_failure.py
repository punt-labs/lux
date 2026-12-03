"""Operation failures distinguish invalid requests from retryable resource faults."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.pty.coded_failure import CodedFailure
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.replies import FailureReply, ReplyCodec

if TYPE_CHECKING:
    from punt_lux.pty.peer import Peer
    from punt_lux.wire.stream.failure_code import FailureCode


class OperationFailure:
    """Turn an operation's exception into the reply that names its category."""

    @staticmethod
    def categorize(error: Exception) -> tuple[FailureCode, bool]:
        """Return the reply ``(code, retryable)`` for ``error``.

        A failure the daemon raised on purpose names its own category. A request
        that fails validation is ``invalid_request``. Anything else failed while
        running, possibly after the operation took effect, so it is a ``fault``.
        """
        if isinstance(error, CodedFailure):
            return error.failure
        return "fault", True

    @staticmethod
    def send(peer: Peer, request_id: int, error: Exception) -> None:
        message = str(error)[:4096] or type(error).__name__
        code, retryable = OperationFailure.categorize(error)
        reply = FailureReply(request_id, message, code, retryable)
        peer.queue(Frame(0, FrameKind.DATA, ReplyCodec.encode(reply)))
