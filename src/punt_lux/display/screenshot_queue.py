"""ScreenshotQueue -- one capture per frame, read before the swap, written elsewhere.

The drawn frame is in the back buffer only until the swap, so the pixels are
read in ``before_swap`` and handed to the connection side unencoded: it writes
the PNG and replies to the requester's generation, so the render thread never
encodes. A read that fails is answered at once. One request waits at a time; a
request that arrives while another waits is answered at once with an error, never
allowed to replace it: the requester of a replaced request would wait out its
whole timeout for a reply that never comes.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.framebuffer_capture import FramebufferCapture
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import QueryResponse

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.handoff import Handoff

logger = logging.getLogger(__name__)

__all__ = ["ScreenshotQueue"]

_METHOD = "screenshot"


@final
class ScreenshotQueue:
    """Holds the requester of the next frame's screenshot until its frame is read."""

    _handoff: Handoff
    _record_error: ErrorRecorder
    _directory: Path
    _waiting: ClientGeneration | None  # None = no screenshot waits for the next frame
    __slots__ = ("_directory", "_handoff", "_record_error", "_waiting")

    def __new__(
        cls, record_error: ErrorRecorder, handoff: Handoff, directory: Path
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = handoff
        self._record_error = record_error
        self._directory = directory
        self._waiting = None
        return self

    def request(self, generation: ClientGeneration) -> None:
        """Take a screenshot for ``generation`` at the next frame, or refuse at once."""
        if self._waiting is not None:
            busy = QueryResponse(
                method=_METHOD,
                error="a screenshot is already waiting for the next frame",
            )
            self._handoff.reply(generation, busy)
            return
        self._waiting = generation

    def before_swap(self) -> None:
        """Read the frame just drawn for the waiting requester, while GL_BACK holds it.

        The pixels go to the connection side to be written; a read that fails is
        answered now with its error.
        """
        generation = self._waiting
        if generation is None:
            return
        self._waiting = None
        try:
            frame = FramebufferCapture.read_frame()
        except ProgrammerError:
            raise
        except Exception as exc:  # the reply carries the failure
            logger.exception("Screenshot read failed")
            self._handoff.reply(generation, self._failed_screenshot(exc))
            return
        self._handoff.post_screenshot(generation, frame, self._directory)

    def _failed_screenshot(self, exc: Exception) -> QueryResponse:
        """Record the failure in the display's log; the reply that carries it."""
        self._record_error("error", str(exc), _METHOD)
        return QueryResponse(method=_METHOD, error=str(exc))
