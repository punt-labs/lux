"""Async I/O on a terminal socket whose mutual TLS handshake already completed."""

from __future__ import annotations

import asyncio
import ssl
from functools import partial
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.tls_residue import TLS_CALL

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["TlsTerminalStream"]


@final
class _Readiness:
    """Fan out one descriptor notification to the operations waiting for it."""

    __slots__ = ("_arm", "_disarm", "_fd", "_waiting")
    _fd: int
    _arm: Callable[[int, Callable[[], None]], None]
    _disarm: Callable[[int], bool]
    _waiting: set[asyncio.Future[None]]

    def __new__(
        cls,
        fd: int,
        arm: Callable[[int, Callable[[], None]], None],
        disarm: Callable[[int], bool],
    ) -> Self:
        self = super().__new__(cls)
        self._fd = fd
        self._arm = arm
        self._disarm = disarm
        self._waiting = set()
        return self

    async def wait(self) -> None:
        waiter = asyncio.get_running_loop().create_future()
        if not self._waiting:
            self._arm(self._fd, self._wake)
        self._waiting.add(waiter)
        try:
            await waiter
        finally:
            self._waiting.discard(waiter)
            if not self._waiting:
                self._disarm(self._fd)

    def _wake(self) -> None:
        self._disarm(self._fd)
        for waiter in self._waiting:
            if not waiter.done():
                waiter.set_result(None)
        self._waiting.clear()


@final
class TlsTerminalStream:
    """Keep the verified TLS socket on one event loop without blocking it."""

    __slots__ = ("_readable", "_socket", "_writable")
    _socket: ssl.SSLSocket
    _readable: _Readiness
    _writable: _Readiness

    def __new__(cls, sock: ssl.SSLSocket) -> Self:
        """Take the authenticated socket from the dialer."""
        loop = asyncio.get_running_loop()
        sock.settimeout(0.0)
        self = super().__new__(cls)
        self._socket = sock
        self._readable = _Readiness(sock.fileno(), loop.add_reader, loop.remove_reader)
        self._writable = _Readiness(sock.fileno(), loop.add_writer, loop.remove_writer)
        return self

    async def read(self, size: int) -> bytes:
        """Read through TLS before waiting for the underlying fd."""
        return await self._retry(lambda: self._socket.recv(size))

    async def send(self, data: bytes) -> None:
        """Write all bytes through TLS, respecting nonblocking backpressure."""
        pending = memoryview(data)
        while pending:
            sent = await self._retry(partial(self._socket.send, pending))
            if not sent:
                raise BrokenPipeError("the Display TLS stream closed while sending")
            pending = pending[sent:]

    async def _retry[T](self, call: Callable[[], T]) -> T:
        while True:
            try:
                with TLS_CALL:
                    return call()
            except ssl.SSLWantReadError:
                await self._readable.wait()
            except ssl.SSLWantWriteError:
                await self._writable.wait()

    async def close(self) -> None:
        """Close after the tunnel has stopped its I/O tasks."""
        self._socket.close()
