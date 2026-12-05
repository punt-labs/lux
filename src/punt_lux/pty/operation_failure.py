"""Operation failures distinguish invalid requests from retryable resource faults."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar

from punt_lux.wire.stream.coded_failure import CodedFailure
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.replies import FailureReply, ReplyCodec

if TYPE_CHECKING:
    from punt_lux.pty.peer import Peer
    from punt_lux.wire.stream.failure_code import FailureCode


class OperationFailure:
    """Turn an operation's exception into the reply that names its category."""

    UNEXPECTED: ClassVar[str] = "the terminal daemon failed while serving the request"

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
        """Queue the failure reply for ``error``."""
        message = OperationFailure._message(request_id, error)
        code, retryable = OperationFailure.categorize(error)
        reply = FailureReply(request_id, message, code, retryable)
        peer.queue(Frame(0, FrameKind.DATA, ReplyCodec.encode(reply)))

    @staticmethod
    def _message(request_id: int, error: Exception) -> str:
        """Return the text the caller reads.

        A failure the daemon raised on purpose has text meant for the caller.
        Any other error may carry paths or internals, so the caller gets a fixed
        message and the daemon's log gets the error.
        """
        if isinstance(error, CodedFailure):
            return str(error)[:4096]
        logging.getLogger(__name__).error(
            "terminal request %d failed", request_id, exc_info=error
        )
        return OperationFailure.UNEXPECTED
