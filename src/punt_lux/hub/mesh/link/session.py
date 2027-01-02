"""One admitted pair; cancellation fences all subsequent reads and writes."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import final

from punt_lux.hub.mesh.link.channel import Channel
from punt_lux.hub.mesh.link.identity import Peer
from punt_lux.wire.mesh.framing import RoomFrame
from punt_lux.wire.mesh.hello import RoomHello


@final
@dataclass(frozen=True, slots=True, eq=False)
class RoomSession:
    """Application capability valid only for this exact authenticated stream."""

    local: Peer
    peer: Peer
    hello: RoomHello
    local_hello: RoomHello
    _channel: Channel
    _expiry: float
    commit_lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False
    )
    _retired: asyncio.Event = field(default_factory=asyncio.Event, init=False)
    _sending: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)
    _inbox: asyncio.Queue[bytes] = field(
        default_factory=lambda: asyncio.Queue(1), init=False
    )

    @property
    def session_id(self) -> str:
        """Return both fresh nonces in dialer-first order on both ends."""
        if self.outbound:
            return self.local_hello.nonce + self.hello.nonce
        return self.hello.nonce + self.local_hello.nonce

    @property
    def outbound(self) -> bool:
        """Only the lexically smaller store can initiate the session."""
        return self.local.instance_id < self.peer.instance_id

    def current(self) -> bool:
        """Check again immediately before a commit or application delivery."""
        try:
            return (
                not self._retired.is_set()
                and not self._channel.writer.is_closing()
                and not self._channel.reader.at_eof()
                and time.time() < self._expiry
                and self._channel.credentials.generation() == self._channel.generation
            )
        except OSError:
            return False

    @property
    def retired(self) -> bool:
        """Expose the terminal state without touching event-loop-owned IO."""
        return self._retired.is_set() or time.time() >= self._expiry

    def _require_current(self) -> None:
        if not self.current():
            raise ConnectionError("Room session retired")

    async def send(self, payload: bytes) -> None:
        """Send one application message; refuse concurrent producers as busy."""
        self._require_current()
        if len(payload) >= RoomFrame.LIMIT:
            raise ValueError("oversized Room application message")
        if self._sending.locked():
            raise BlockingIOError("Room sender busy")
        async with self._sending:
            await self._channel.write(b"D" + payload)
            self._require_current()

    async def receive(self) -> bytes:
        """Receive one application message from this session only."""
        self._require_current()
        try:
            payload = await self._inbox.get()
        except asyncio.QueueShutDown as exc:
            raise ConnectionError("Room session retired") from exc
        self._inbox.task_done()
        self._require_current()
        return payload

    def retire(self) -> None:
        """Invalidate the capability before transport and handler teardown."""
        # Deny new work synchronously. The board handler drains any admitted
        # commit off the event loop before completing session teardown.
        self._retired.set()
        self._inbox.shutdown(immediate=True)
        self._channel.abort()

    async def _read(self) -> None:
        while True:
            async with asyncio.timeout(31):
                body = await self._channel.read()
                self._require_current()
                if body.startswith(b"D"):
                    await self._inbox.put(body[1:])
                    del body
                elif body != b"H":
                    raise ValueError("unexpected Room message")

    async def _monitor(self) -> None:
        next_beat = time.monotonic() + 10
        while self.current():
            await asyncio.sleep(min(1, max(0, self._expiry - time.time())))
            if time.monotonic() >= next_beat:
                self._require_current()
                await self._channel.write(b"H")
                next_beat = time.monotonic() + 10

    async def serve(self, handler: Callable[[RoomSession], Awaitable[None]]) -> None:
        """End all work on EOF, rotation, expiry, or handler completion."""
        self._require_current()
        tasks = [
            asyncio.create_task(self._read()),
            asyncio.create_task(self._monitor()),
            asyncio.ensure_future(handler(self)),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            self.retire()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
