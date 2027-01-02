"""Answer a request, relayed by the Hub, to open a path."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from contextvars import ContextVar
from typing import Self, final

from punt_lux.client.request_server import RequestRefusedError, RequestServer
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.files_requests import OpenFilesRequest

from .click_queue import ClickQueue
from .open_refused import OpenRefusedError
from .open_target import Arrival, OpenTarget

__all__ = ["OpenService"]

type Opener = Callable[[OpenTarget, TerminalOrigin], Awaitable[Arrival]]

_PERMIT: ContextVar[str | None] = ContextVar("files_permit", default=None)


@final
class OpenService:
    """Serve ``open`` in order with clicks, and word why a path was not opened."""

    _queue: ClickQueue
    _open: Opener
    __slots__ = ("_open", "_queue")

    @staticmethod
    def permit() -> str | None:
        """Return the one-use show permission of this queued job alone."""
        return _PERMIT.get()

    def __new__(cls, queue: ClickQueue, opener: Opener) -> Self:
        """Run each request on ``queue``, showing what it names with ``opener``."""
        self = super().__new__(cls)
        self._queue = queue
        self._open = opener
        return self

    async def serve(
        self, service: str, operation: str, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        """Open the path asked for and return what was shown.

        Raises:
            RequestRefusedError: it was not opened; the reason says why.
        """
        if service != OpenFilesRequest.SERVICE or operation not in (
            OpenFilesRequest.OPERATION,
            "open_scoped",
        ):
            reason = f"Files does not serve the operation {operation}"
            raise RequestRefusedError("not_found", reason)
        if not isinstance(path := payload.get("path"), str):
            raise RequestRefusedError("invalid_request", "a path is needed")
        permit = payload.get("files_permit") if operation == "open_scoped" else None
        if operation == "open_scoped" and (
            not isinstance(permit, str) or len(permit) != 32
        ):
            raise RequestRefusedError("rejected", "Files authorization required")
        origin = RequestServer.current_origin()
        replies: list[dict[str, object]] = []

        async def job() -> None:
            target = await asyncio.to_thread(OpenTarget.of, path)
            token = _PERMIT.set(permit if isinstance(permit, str) else None)
            try:
                arrival = await self._open(target, origin)
            finally:
                _PERMIT.reset(token)
            replies.append(arrival.reply(target.full))

        try:
            await self._queue.put(job)
        except OpenRefusedError as refusal:
            raise RequestRefusedError(refusal.code, str(refusal)) from refusal
        return replies[0]
