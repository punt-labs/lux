"""ScreenshotWriter -- encodes and writes captured frames off every busy thread."""

from __future__ import annotations

import logging
import os
import stat
import tempfile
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

__all__ = ["ScreenshotWriter"]

_METHOD = "screenshot"


@final
class ScreenshotWriter:
    """Writes each captured frame as a PNG on its own worker, then posts the reply.

    The render thread only reads the pixels; neither it nor the connection loop
    waits on the PNG encode. The reply goes back through the outbox like any
    other, so the loop sends it on its next pass. A frame that cannot be written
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
        """Write ``captured`` on the worker and reply to its requester."""
        self._pool.submit(self._write, captured)

    def close(self) -> None:
        """Finish the writes in flight and stop the worker."""
        self._pool.shutdown(wait=True)

    def _write(self, captured: ScreenshotCaptured) -> None:
        try:
            response = QueryResponse(
                method=_METHOD, result={"path": self._save(captured)}
            )
        except ProgrammerError:
            raise
        except Exception as exc:  # worker boundary: the reply carries the failure
            logger.exception("Screenshot write failed")
            self._record_error("error", str(exc), _METHOD)
            response = QueryResponse(method=_METHOD, error=str(exc))
        self._post(Reply(captured.generation, response))

    @staticmethod
    def _save(captured: ScreenshotCaptured) -> str:
        """Write the PNG owner-only into the display's own directory.

        The directory is created by this process at mode 0700 and refused if
        another user owns it: a shared temporary root would let that user
        pre-create it and redirect the write. The file is opened once, by
        descriptor, so no path is reopened after the exclusive create.
        """
        directory = captured.directory
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.stat()
        if info.st_uid != os.getuid() or not stat.S_ISDIR(info.st_mode):
            msg = f"screenshot directory {directory} is not owned by this user"
            raise PermissionError(msg)
        fd, path = tempfile.mkstemp(
            suffix=".png", prefix="lux-screenshot-", dir=directory
        )
        with os.fdopen(fd, "wb") as f:
            captured.frame.write_png(f)
        return path
