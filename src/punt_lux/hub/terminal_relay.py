"""Relay terminal byte streams without interpreting the terminal protocol."""

from __future__ import annotations

import asyncio
import errno
import logging
import os
import socket
import stat
from contextlib import asynccontextmanager, suppress
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.kernel.credentials import PeerCredentials
from punt_lux.kernel.home_paths import LuxHome

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from punt_lux.kernel.hub_paths import HubPaths

__all__ = ["TerminalRelay"]

logger = logging.getLogger(__name__)
_CHUNK_SIZE = 64 * 1024
_CLOSE_TIMEOUT = 1.0


@final
class TerminalRelay:
    """Own a local listener and the two legs of each admitted stream."""

    _listen_path: Path
    _upstream_path: Path
    _connections: set[asyncio.Task[None]]
    _accepting: bool
    __slots__ = ("_accepting", "_connections", "_listen_path", "_upstream_path")

    def __new__(cls, listen_path: Path, upstream_path: Path) -> Self:
        """Set the paths of the relay listener and the terminal daemon."""
        if listen_path.resolve() == upstream_path.resolve():
            raise ValueError("terminal relay cannot dial itself")
        self = super().__new__(cls)
        self._listen_path = listen_path
        self._upstream_path = upstream_path
        self._connections = set()
        self._accepting = False
        return self

    @classmethod
    def for_hub(cls, paths: HubPaths) -> Self:
        """Resolve relay paths under the Hub root, with an upstream override."""
        override = os.environ.get("LUX_PTY_SOCKET")
        upstream = LuxHome(paths.dir).pty_socket if override is None else Path(override)
        return cls(paths.terminal_relay_socket, upstream)

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        """Listen for the context lifetime; close all transports before returning.

        Raises:
            OSError: The listener could not be bound or secured.
        """
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            self._bind(listener)
            socket_entry = self._listen_path.lstat()
            try:
                server = await asyncio.start_unix_server(
                    self._accept, sock=listener, limit=_CHUNK_SIZE, start_serving=False
                )
                try:
                    self._accepting = True
                    await server.start_serving()
                    yield
                finally:
                    self._accepting = False
                    server.close()
                    connections = tuple(self._connections)
                    for connection in connections:
                        connection.cancel()
                    await asyncio.gather(*connections, return_exceptions=True)
                    await server.wait_closed()
            finally:
                with suppress(FileNotFoundError):
                    if os.path.samestat(socket_entry, self._listen_path.lstat()):
                        self._listen_path.unlink()

    def _bind(self, listener: socket.socket) -> None:
        self._remove_stale_socket()
        listener.bind(str(self._listen_path))
        try:
            self._listen_path.chmod(0o600)
        except OSError:
            self._listen_path.unlink(missing_ok=True)
            raise

    def _remove_stale_socket(self) -> None:
        try:
            mode = self._listen_path.lstat().st_mode
        except FileNotFoundError:
            return
        if not stat.S_ISSOCK(mode):
            raise FileExistsError(errno.EEXIST, "not a socket", self._listen_path)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(0)
            if probe.connect_ex(str(self._listen_path)) == errno.ECONNREFUSED:
                self._listen_path.unlink(missing_ok=True)
                return
        raise OSError(errno.EADDRINUSE, "terminal relay is live", self._listen_path)

    def _accept(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        if not self._accepting:
            writer.close()
            return
        connection = asyncio.create_task(self._relay(reader, writer))
        self._connections.add(connection)
        connection.add_done_callback(partial(self._connection_done, writer))

    def _connection_done(
        self, writer: asyncio.StreamWriter, task: asyncio.Task[None]
    ) -> None:
        self._connections.discard(task)
        # Cancellation before the coroutine's first step skips its finally blocks.
        if task.cancelled():
            writer.close()
        elif error := task.exception():
            logger.error("terminal relay task failed", exc_info=error)

    async def _relay(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        writers: tuple[asyncio.StreamWriter, ...] = (writer,)
        try:
            self._authenticate(writer)
            upstream_reader, upstream_writer = await asyncio.open_unix_connection(
                self._upstream_path, limit=_CHUNK_SIZE
            )
            writers = (writer, upstream_writer)
            self._authenticate(upstream_writer)
            await self._exchange(reader, writer, upstream_reader, upstream_writer)
        except OSError as error:
            logger.debug("terminal relay connection ended: %s", error)
        finally:
            await self._close(*writers)

    @staticmethod
    def _authenticate(writer: asyncio.StreamWriter) -> None:
        peer = cast("socket.socket", writer.get_extra_info("socket"))
        PeerCredentials.require_same_user(peer)

    @classmethod
    async def _exchange(
        cls,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        upstream_reader: asyncio.StreamReader,
        upstream_writer: asyncio.StreamWriter,
    ) -> None:
        outgoing = asyncio.create_task(cls._pipe(reader, upstream_writer))
        incoming = asyncio.create_task(cls._pipe(upstream_reader, writer))
        pumps = (outgoing, incoming)
        try:
            await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for pump in pumps:
                pump.cancel()
            for result in await asyncio.gather(*pumps, return_exceptions=True):
                if isinstance(result, BaseException) and not isinstance(
                    result, asyncio.CancelledError
                ):
                    raise result

    @staticmethod
    async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        while chunk := await reader.read(_CHUNK_SIZE):
            writer.write(chunk)
            await writer.drain()

    @classmethod
    async def _close(cls, *writers: asyncio.StreamWriter) -> None:
        for writer in writers:
            writer.close()
        await asyncio.gather(*(cls._wait_closed(writer) for writer in writers))

    @staticmethod
    async def _wait_closed(writer: asyncio.StreamWriter) -> None:
        closed = asyncio.shield(writer.wait_closed())
        try:
            async with asyncio.timeout(_CLOSE_TIMEOUT):
                await asyncio.shield(closed)
        except TimeoutError:
            writer.transport.abort()
            with suppress(OSError):
                await closed
        except OSError:
            pass
