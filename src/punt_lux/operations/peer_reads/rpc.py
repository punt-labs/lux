"""Request/reply correlation on the frame lane of one authenticated session."""

from __future__ import annotations

import asyncio
import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import CancelledError, Future
from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.operations.peer_reads.owner import FrameOwner
    from punt_lux.operations.peer_reads.pages import Session


@runtime_checkable
class FrameLink(Protocol):
    """The dispatcher supplies only frame traffic, serialized with other writes."""

    @property
    def session(self) -> Session:
        """Return the authenticated RoomSession behind this lane."""
        ...

    async def send(self, payload: bytes) -> None:
        """Send one bounded message on the frame lane."""
        ...

    async def receive(self) -> bytes:
        """Receive a frame message, or raise on disconnect."""
        ...


@final
class FrameRPC:
    """Own one frame lane on the Hub event loop. Operations call from workers."""

    __slots__ = ("_closed", "_link", "_loop", "_owner", "_pending", "_thread")
    _link: FrameLink
    _owner: FrameOwner
    _loop: asyncio.AbstractEventLoop
    _pending: dict[bytes, asyncio.Future[bytes]]
    _closed: bool
    _thread: int

    def __new__(cls, link: FrameLink, owner: FrameOwner) -> Self:
        self = super().__new__(cls)
        self._link = link
        self._loop = asyncio.get_running_loop()
        self._thread = threading.get_ident()
        self._owner = owner
        self._pending = {}
        self._closed = False
        return self

    @property
    def session(self) -> Session:
        """Return the exact capability used by the dispatcher."""
        return self._link.session

    def request(self, payload: bytes, *, current: Callable[[], bool]) -> bytes:
        """Bound admission and one page separately. Never stop the shared link."""
        if self._closed or not self.session.current() or not current():
            raise ConnectionError("frame link retired")
        if threading.get_ident() == self._thread:
            raise BlockingIOError("frame request requires a worker thread")
        return self._wait(self._submit(payload), current)

    def _submit(self, payload: bytes) -> Future[bytes]:
        task = self._request(payload)
        try:
            return asyncio.run_coroutine_threadsafe(task, self._loop)
        except RuntimeError as exc:
            task.close()
            raise ConnectionError("frame loop closed") from exc

    def _wait(self, future: Future[bytes], current: Callable[[], bool]) -> bytes:
        deadline = time.monotonic() + 75
        try:
            while current() and self.session.current():
                try:
                    return future.result(0.1)
                except TimeoutError:
                    if future.done():
                        return future.result()
                    if time.monotonic() >= deadline:
                        raise
            raise ConnectionError("frame visit ended")
        except CancelledError as exc:
            raise ConnectionError("frame request cancelled") from exc
        finally:
            future.cancel()

    async def _request(self, payload: bytes) -> bytes:
        if self._closed or len(self._pending) >= 8:
            raise BlockingIOError("frame link busy")
        token = secrets.token_bytes(16)
        pending: asyncio.Future[bytes] = self._loop.create_future()
        self._pending[token] = pending
        try:
            async with asyncio.timeout(15):
                await self._link.send(b"?" + token + payload)
            async with asyncio.timeout(60):
                return await pending
        finally:
            self._pending.pop(token, None)

    async def run(self) -> None:
        """Deliver replies while a worker projects one inbound page at a time."""
        try:
            async with asyncio.TaskGroup() as group:
                serving: asyncio.Task[None] | None = None
                while self.session.current():
                    message = await self._link.receive()
                    if len(message) < 17:
                        raise ValueError("short frame RPC")
                    if message.startswith(b"?"):
                        if serving is None or serving.done():
                            serving = group.create_task(self._respond(message))
                        else:
                            await self._send(b"-" + message[1:17])
                    else:
                        self._deliver(message)
        finally:
            self._closed = True
            for pending in self._pending.values():
                pending.cancel()

    def _deliver(self, message: bytes) -> None:
        if message[:1] not in {b"!", b"-"}:
            raise ValueError("unknown frame RPC")
        pending = self._pending.get(message[1:17])
        if pending is None or pending.done():
            return
        if message.startswith(b"-"):
            pending.set_exception(BlockingIOError("frame owner busy"))
        else:
            pending.set_result(message[17:])

    async def _respond(self, message: bytes) -> None:
        token = message[1:17]
        try:
            reply = await asyncio.to_thread(
                self._owner.respond, self.session, message[17:]
            )
        except (OSError, ValueError):
            await self._send(b"-" + token)
        else:
            await self._send(b"!" + token + reply)

    async def _send(self, message: bytes) -> None:
        if self.session.current():
            try:
                async with asyncio.timeout(15):
                    await self._link.send(message)
            except (BlockingIOError, TimeoutError):
                # The requester has its own deadline; retire just this page.
                return
