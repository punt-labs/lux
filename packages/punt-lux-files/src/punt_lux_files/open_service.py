"""Answer a request, relayed by the Hub, to open a path."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Self, final

from punt_lux.client.request_server import RequestRefusedError, RequestServer
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.files_requests import OpenFilesRequest

from .click_queue import ClickQueue
from .open_refused import OpenRefusedError
from .open_target import Arrival, OpenTarget

__all__ = ["OpenService"]

type Opener = Callable[[OpenTarget, TerminalOrigin], Awaitable[Arrival]]


@final
class OpenService:
    """Serve ``open`` in order with clicks, and word why a path was not opened."""

    _queue: ClickQueue
    _open: Opener
    __slots__ = ("_open", "_queue")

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
        if (service, operation) != (
            OpenFilesRequest.SERVICE,
            OpenFilesRequest.OPERATION,
        ):
            reason = f"Files does not serve the operation {operation}"
            raise RequestRefusedError("not_found", reason)
        if not isinstance(path := payload.get("path"), str):
            raise RequestRefusedError("invalid_request", "a path is needed")
        origin = RequestServer.current_origin()
        replies: list[dict[str, object]] = []

        async def job() -> None:
            target = await asyncio.to_thread(OpenTarget.of, path)
            arrival = await self._open(target, origin)
            replies.append(arrival.reply(target.full))

        try:
            await self._queue.put(job)
        except OpenRefusedError as refusal:
            raise RequestRefusedError(refusal.code, str(refusal)) from refusal
        return replies[0]
