"""ScreenshotEncoder -- encodes captured frames off every busy thread."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.outbound import Reply
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import QueryResponse

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.outbound import Outbound
    from punt_lux.display.connection.screenshot_captured import ScreenshotCaptured
    from punt_lux.display.display_log import ErrorRecorder

logger = logging.getLogger(__name__)

__all__ = ["ScreenshotEncoder"]

_METHOD = "screenshot"


@final
class ScreenshotEncoder:
    """Encodes each captured frame on its own worker, then posts the reply.

    The render thread only reads the pixels; neither it nor the connection loop
    waits on the PNG encode. The reply goes back through the outbox like any
    other, so the loop sends it on its next pass. A frame that cannot be encoded
    is answered with its error, and the error is recorded in the display's log.
    """

    _post: Callable[[Outbound], None]
    _record_error: ErrorRecorder
    _pool: ThreadPoolExecutor
    __slots__ = ("_pool", "_post", "_record_error")

    def __new__(
        cls, post: Callable[[Outbound], None], record_error: ErrorRecorder
    ) -> Self:
        self = super().__new__(cls)
        self._post = post
        self._record_error = record_error
        self._pool = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="lux-display-screenshots"
        )
        return self

    def submit(self, captured: ScreenshotCaptured) -> None:
        """Encode ``captured`` on the worker and reply to its requester."""
        self._pool.submit(self._encode, captured)

    def close(self) -> None:
        """Finish the encodes in flight and stop the worker."""
        self._pool.shutdown(wait=True)

    def _encode(self, captured: ScreenshotCaptured) -> None:
        try:
            picture = captured.frame.screenshot()
            response = QueryResponse(
                method=_METHOD, result=picture.model_dump(exclude={"kind"})
            )
        except ProgrammerError:
            raise
        except Exception as exc:  # worker boundary: the reply carries the failure
            logger.exception("Screenshot encode failed")
            # An empty error reads as success, so a textless exception is named.
            reason = str(exc) or type(exc).__name__
            self._record_error("error", reason, _METHOD)
            response = QueryResponse(method=_METHOD, error=reason)
        self._post(Reply(captured.generation, response))
