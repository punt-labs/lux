"""Byte streams for the Hub's terminal tunnel."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Protocol, Self, final

__all__ = ["TerminalStream", "UnixTerminalStream"]


class TerminalStream(Protocol):
    """The operations common to a Unix stream and an authenticated TLS stream."""

    async def read(self, size: int) -> bytes:
        """Read up to size bytes, or return empty bytes at EOF."""
        ...

    async def send(self, data: bytes) -> None:
        """Send all bytes with backpressure."""
        ...

    async def close(self) -> None:
        """Close the transport."""
        ...


@final
class UnixTerminalStream:
    """An asyncio Unix stream pair."""

    __slots__ = ("_reader", "_writer")
    _reader: asyncio.StreamReader
    _writer: asyncio.StreamWriter

    def __new__(
        cls, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> Self:
        """Take ownership of the stream pair."""
        self = super().__new__(cls)
        self._reader = reader
        self._writer = writer
        return self

    async def read(self, size: int) -> bytes:
        """Read up to size bytes."""
        return await self._reader.read(size)

    async def send(self, data: bytes) -> None:
        """Send all bytes with backpressure."""
        self._writer.write(data)
        await self._writer.drain()

    async def close(self) -> None:
        """Close, aborting a Unix writer that fails to drain."""
        self._writer.close()
        closed = asyncio.shield(self._writer.wait_closed())
        try:
            async with asyncio.timeout(1.0):
                await asyncio.shield(closed)
        except TimeoutError:
            self._writer.transport.abort()
            with suppress(OSError):
                await closed
        except OSError:
            pass
