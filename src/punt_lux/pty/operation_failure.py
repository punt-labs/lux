"""Operation failures distinguish invalid requests from retryable resource faults."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.pty.core import SessionError
from punt_lux.pty.session_refusal import SessionRefusalError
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

        A refusal the daemon raised on purpose names its own code. A bad request
        is ``invalid_request``. Anything else failed while running, possibly after
        the operation took effect, so it is a ``fault``.
        """
        if isinstance(error, SessionRefusalError):
            return error.code, False
        if isinstance(error, SessionError):
            return error.code, True
        if isinstance(error, ValueError):
            return "invalid_request", False
        return "fault", True

    @staticmethod
    def send(peer: Peer, request_id: int, error: Exception) -> None:
        message = str(error)[:4096] or type(error).__name__
        code, retryable = OperationFailure.categorize(error)
        reply = FailureReply(request_id, message, code, retryable)
        peer.queue(Frame(0, FrameKind.DATA, ReplyCodec.encode(reply)))
