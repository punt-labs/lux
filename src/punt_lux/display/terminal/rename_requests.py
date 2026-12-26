"""RenameRequests -- the names sent to the daemon and not yet answered."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.stream.control import ControlCodec
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.rename_request import RenameRefused, RenameRequest
from punt_lux.wire.stream.replies import ReplyCodec

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.wire.stream.rename_request import RenameAnswer

__all__ = ["RenameRequests"]


@final
class RenameRequests:
    """Send each rename and hand the daemon's answer back to whoever asked."""

    UNREACHABLE = "cannot reach the terminal service; try again"
    _LOST = "lost the terminal service; the name may not have changed"

    _send: Callable[[Frame], None]
    _pending: dict[int, tuple[RenameRequest, Callable[[RenameAnswer], None]]]
    __slots__ = ("_pending", "_send")

    def __new__(cls, send: Callable[[Frame], None]) -> Self:
        self = super().__new__(cls)
        self._send = send
        self._pending = {}
        return self

    def send(
        self,
        request_id: int,
        session: str,
        label: str,
        answer: Callable[[RenameAnswer], None],
    ) -> None:
        """Ask for the name; ``answer`` is called once with what became of it."""
        request = RenameRequest(request_id, session, label)
        self._pending[request_id] = (request, answer)
        self._send(Frame(0, FrameKind.DATA, ControlCodec.encode(request)))

    def refuse(self, answer: Callable[[RenameAnswer], None]) -> None:
        """Say a rename cannot be asked: the link is not ready."""
        answer(RenameRefused(self.UNREACHABLE, retryable=True))

    def consume(self, data: bytes) -> bool:
        """Answer the rename the reply ``data`` is for; report whether it was one."""
        if not self._pending:  # nothing to answer, so the reply is not ours to read
            return False
        reply = ReplyCodec.decode(data)
        if (pending := self._pending.get(reply.request_id)) is None:
            return False
        request, answer = pending
        said = request.answered_by(reply)  # a bad reply leaves it to abandon()
        del self._pending[reply.request_id]
        answer(said)
        return True

    def abandon(self) -> None:
        """Tell each rename still waiting that no answer is coming."""
        lost, self._pending = tuple(self._pending.values()), {}
        for _request, answer in lost:
            answer(RenameRefused(self._LOST, retryable=True))
