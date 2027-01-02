"""ScreenshotQueue -- one capture per frame, read before the swap, written elsewhere.

Room pixels are read in ``before_swap`` and handed to the connection side
unencoded. It encodes the PNG and replies to the requester's generation.
A read that fails is answered at once. One request waits at a time. A
peer has one query in flight, so a second from the waiting connection says it
gave up on the first: the second takes its place and the first is never
answered. A request from another connection is refused at once, never allowed to
replace the waiting one, whose requester would wait out its whole timeout.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.framebuffer_capture import ScreenReadError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.raw_frame import RoomFrame
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.handoff import Handoff
    from punt_lux.wire.model import QueryRequest, QueryResponse

logger = logging.getLogger(__name__)

__all__ = ["ScreenshotQueue"]


@final
class ScreenshotQueue:
    """Holds the request for the next frame's screenshot until its frame is read."""

    _handoff: Handoff
    _record_error: ErrorRecorder
    # None = no screenshot waits for the next frame
    _waiting: tuple[ClientGeneration, QueryRequest] | None
    _capture: Callable[[str], RoomFrame]
    __slots__ = ("_capture", "_handoff", "_record_error", "_waiting")

    def __new__(
        cls,
        record_error: ErrorRecorder,
        handoff: Handoff,
        capture: Callable[[str], RoomFrame],
    ) -> Self:
        self = super().__new__(cls)
        self._capture = capture
        self._handoff = handoff
        self._record_error = record_error
        self._waiting = None
        return self

    def request(self, generation: ClientGeneration, request: QueryRequest) -> None:
        """Take a screenshot for ``generation`` at the next frame, or refuse at once."""
        if self._waiting is not None and self._waiting[0] != generation:
            busy = request.failed("a screenshot is already waiting for the next frame")
            self._handoff.reply(generation, busy)
            return
        self._waiting = (generation, request)

    def departed(self, generation: ClientGeneration) -> None:
        """Cancel the departed generation's request before allocating any pixels."""
        if self._waiting is not None and self._waiting[0] == generation:
            self._waiting = None

    def before_swap(self) -> None:
        """Capture only the permanent Room ID resolved by the Hub.

        The pixels go to the connection side to be encoded; a read that fails is
        answered now with its error.
        """
        if self._waiting is None:
            return
        generation, request = self._waiting
        self._waiting = None
        try:
            match request.params:
                case {"room_id": str(ident)} if (
                    ident.strip() and len(request.params) == 1
                ):
                    frame = self._capture(ident)
                case _:
                    raise ScreenReadError("screenshot requires Room membership")
        except ScreenReadError as exc:
            logger.error("Screenshot failed: %s", exc)
            self._handoff.reply(generation, self._failed_screenshot(request, str(exc)))
            return
        self._handoff.post_screenshot(generation, request, frame)

    def _failed_screenshot(self, request: QueryRequest, reason: str) -> QueryResponse:
        """Record the failure in the display's log; the reply that carries it."""
        self._record_error("error", reason, request.method)
        return request.failed(reason)
