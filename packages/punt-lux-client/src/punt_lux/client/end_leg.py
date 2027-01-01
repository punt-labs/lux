"""EndLeg — the listen-leg side of an owner's end handling (DES-109).

The Hub's relayed ``frame.end`` requests arrive on the owner's listen leg and are
served as tasks, one each, so the receive loop keeps reading and renewing the lease.
When a handshake's owed end could not be handled, the owner leaves the leg and
retries; this object also keeps count of those failures, so the wait between
attempts grows instead of looping.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.client.request_server import RequestServer
from punt_lux.wire.model.messages.end_notices import OwedEnd

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.client.request_server import RequestHandler
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.relay_frames import RequestFrame

__all__ = ["EndLeg", "OwnerClose", "Sender"]

# The wait after a handshake whose owed end failed doubles from the first to the cap.
_BASE_RETRY_SECONDS = 0.1
_MAX_RETRY_SECONDS = 5.0


@final
class OwnerClose:
    """Limit a handler's removals to the showing it was asked to end."""

    _current: ContextVar[OwedEnd | None] = ContextVar("owner_close", default=None)

    @classmethod
    @contextmanager
    def serving(cls, frame: str, generation: FrameGeneration) -> Generator[None]:
        """Restore the previous context on completion, failure or cancellation."""
        token = cls._current.set(OwedEnd(frame_id=frame, generation=generation))
        try:
            yield
        finally:
            cls._current.reset(token)

    @classmethod
    def current(cls) -> OwedEnd | None:
        """Return the condition inherited by this handler's REST workers."""
        return cls._current.get()


class Sender(Protocol):
    """The one method of a connection an owner's end handling needs."""

    async def send(self, text: str, /) -> None:
        """Send one text frame."""
        ...


@final
class EndLeg:
    """Serve relayed end requests, and pace the retries of a failed handshake."""

    _requests: RequestServer
    _failures: int
    _starting: dict[asyncio.Task[None], asyncio.Future[None]]
    __slots__ = ("_failures", "_requests", "_starting")

    def __new__(cls, serve: RequestHandler) -> Self:
        self = super().__new__(cls)
        self._requests = RequestServer(serve)
        self._starting = {}
        self._failures = 0
        return self

    def bind(self, connection: Sender) -> None:
        """Answer on ``connection`` from now on; each session binds its own."""
        self._requests.bind(connection)

    def start(self, frame: RequestFrame) -> asyncio.Future[None]:
        """Signal when this request starts its handler or finishes without one."""
        started = asyncio.get_running_loop().create_future()
        task = self._requests.start(frame)
        self._starting[task] = started
        task.add_done_callback(self._release_clicks)
        return started

    def starting_handler(self) -> None:
        """Wake waiting clicks on the next loop turn, after async handler entry."""
        task = asyncio.current_task()
        if task is not None:
            self._release_clicks(task)

    def _release_clicks(self, task: asyncio.Task[None]) -> None:
        started = self._starting.pop(task, None)
        if started is not None and not started.done():
            started.set_result(None)

    def cancel_all(self) -> None:
        """Cancel the requests still in flight when the session ends."""
        self._requests.cancel_all()

    def retry_delay(self) -> float:
        """Count a handshake whose owed end failed; return the wait before the next."""
        self._failures += 1
        return float(min(_BASE_RETRY_SECONDS * 2**self._failures, _MAX_RETRY_SECONDS))

    def settled(self) -> None:
        """Note that every owed end of a handshake was handled."""
        self._failures = 0
