"""Carry this Hub's terminal stream to its Display, apart from the scene link.

The Hub dials, as it does for scenes, so a local and a remote Hub serve their
terminals the same way. Bytes are piped to this Hub's own ``luxd-pty`` and never
interpreted.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import ssl
import struct
import threading
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self, cast, final

from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.terminal_stream import UnixTerminalStream
from punt_lux.hub.tls_terminal_stream import TlsTerminalStream
from punt_lux.kernel.credentials import PeerCredentials
from punt_lux.kernel.first_report import FirstReport
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.frame_header import HEADER_FORMAT, HEADER_SIZE

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from punt_lux.hub.display_dialer import DisplayDialer
    from punt_lux.hub.terminal_stream import TerminalStream
    from punt_lux.kernel.hub_paths import HubPaths

__all__ = ["TerminalTunnel"]

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 64 * 1024
_ACCEPT_LIMIT = 4096
_DIAL_TIMEOUT = 5.0
_FIRST_RETRY_S = 0.5
_RETRY_LIMIT_S = 5.0
# A Display that takes the connection and drops it unused within this long is
# refusing the Hub; redialling it quickly only fills both logs.
_BRIEF_LINK_S = 5.0
_BRIEF_RETRY_LIMIT_S = 30.0

# How one offered connection ended.
type _Ending = Literal["used", "closed", "dropped", "failed"]


@final
class _RedialPace:
    """How long to wait before the next dial, given how the last one ended.

    Failures and drops slow down separately, so a Display restart is met with
    the short delays even after a long run of drops.
    """

    _failed: float
    _dropped: float
    __slots__ = ("_dropped", "_failed")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._failed = self._dropped = _FIRST_RETRY_S
        return self

    @staticmethod
    def unused(lasted: float) -> _Ending:
        """Name the end of a connection the Display closed without using."""
        return "dropped" if lasted < _BRIEF_LINK_S else "closed"

    def after(self, ending: _Ending) -> float:
        """Return the seconds to wait after a connection that ended this way."""
        match ending:
            case "used" | "closed":
                self._failed = self._dropped = _FIRST_RETRY_S
                return 0.0 if ending == "used" else _FIRST_RETRY_S
            case "dropped":
                self._failed = _FIRST_RETRY_S
                self._dropped = min(self._dropped * 2, _BRIEF_RETRY_LIMIT_S)
                return self._dropped
            case "failed":
                self._dropped = _FIRST_RETRY_S
                self._failed = min(self._failed * 2, _RETRY_LIMIT_S)
                return self._failed


class _LegLostError(OSError):
    """A leg of a piped terminal failed; the text says which side and why."""

    _ending: str

    @classmethod
    def of(cls, side: str, cause: Exception) -> Self:
        """Say that the link to ``side`` failed with ``cause``."""
        error = cls(f"the link to {side} failed: {cause}")
        error._ending = f"terminal link to {side} ended: {cause}"
        return error

    @property
    def ending(self) -> str:
        """Return the same as a plain fact, for a link that was in use."""
        return self._ending


@final
class _Leg:
    """One side of a terminal connection, whose failures name that side."""

    _side: str
    _stream: TerminalStream
    __slots__ = ("_side", "_stream")

    def __new__(cls, side: str, stream: TerminalStream) -> Self:
        self = super().__new__(cls)
        self._side = side
        self._stream = stream
        return self

    @property
    def side(self) -> str:
        """Return who is at the far end."""
        return self._side

    async def read(self, size: int) -> bytes:
        """Return up to ``size`` bytes; empty once the side has ended normally."""
        try:
            return await self._stream.read(size)
        except (OSError, EOFError, ValueError, RuntimeError) as error:
            raise self._lost(error) from error

    async def send(self, data: bytes) -> None:
        """Send all of ``data`` to this side."""
        try:
            await self._stream.send(data)
        except (OSError, EOFError, ValueError, RuntimeError) as error:
            raise self._lost(error) from error

    async def pipe_to(self, sink: _Leg) -> None:
        """Copy this side to ``sink`` until this side ends."""
        while chunk := await self.read(_CHUNK_SIZE):
            await sink.send(chunk)

    async def close(self) -> None:
        await self._stream.close()

    def _lost(self, error: Exception) -> _LegLostError:
        return _LegLostError.of(self._side, error)


@final
class TerminalTunnel:
    """Keep one terminal connection to the Display, piped to the local daemon.

    One connection is held idle until the Display speaks on it; only then is the
    daemon dialled. When either leg ends, both close and the Display is redialled.
    """

    _dialer: DisplayDialer
    _upstream_path: Path
    # Apart, so that reaching the Display clears its failures and no others.
    _link_failures: FirstReport
    _daemon_failures: FirstReport
    # Also apart: an ordinary close can end a link so, and must not silence a fault.
    _endings: FirstReport
    _display_name: str
    __slots__ = (
        "_daemon_failures",
        "_dialer",
        "_display_name",
        "_endings",
        "_link_failures",
        "_upstream_path",
    )

    def __new__(cls, dialer: DisplayDialer, upstream_path: Path) -> Self:
        """Set how the Display is dialled and where the terminal daemon listens."""
        self = super().__new__(cls)
        self._dialer = dialer
        self._upstream_path = upstream_path
        self._link_failures = FirstReport(logger)
        self._daemon_failures = FirstReport(logger)
        self._endings = FirstReport(logger, level=logging.INFO)
        self._display_name = "the Display"  # the dial adds where it is
        return self

    @classmethod
    def for_hub(cls, paths: HubPaths, dialer: DisplayDialer | None = None) -> Self:
        """Dial the Hub's Display; serve the daemon under the Hub root or override."""
        override = os.environ.get("LUX_PTY_SOCKET")
        upstream = LuxHome(paths.dir).pty_socket if override is None else Path(override)
        if dialer is None:
            dialer = HandshakeConnector(
                name="lux-hub-terminal", kind="terminal", auto_spawn=False
            )
        return cls(dialer, upstream)

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        """Serve for the context lifetime; close both legs before returning."""
        serving = asyncio.create_task(self._serve(), name="terminal-tunnel")
        try:
            yield
        finally:
            serving.cancel()
            with suppress(asyncio.CancelledError):
                await serving

    async def _serve(self) -> None:
        pace = _RedialPace()
        while True:
            try:
                ending = await self._serve_one()
            except (OSError, EOFError, ValueError, RuntimeError) as error:
                # DisplayNotConnectedError is an OSError or RuntimeError subclass.
                # asyncio's TimeoutError carries no text of its own.
                message = str(error) or f"{self._display_name} did not answer"
                self._link_failures.report(message, "terminal tunnel: %s", message)
                ending = "failed"
            await asyncio.sleep(pace.after(ending))

    async def _serve_one(self) -> _Ending:
        """Offer one connection, pipe it if used, and say how it ended."""
        display = await self._offer()
        clock = asyncio.get_running_loop().time
        offered = clock()
        self._link_failures.recovered()
        self._endings.recovered()
        legs = [display]
        try:
            if not (first := await display.read(_CHUNK_SIZE)):
                lasted = clock() - offered
                if (ending := _RedialPace.unused(lasted)) == "dropped":
                    self._link_failures.report(
                        ending,
                        "terminal tunnel: %s closed a terminal connection"
                        " unused after %.1fs",
                        display.side,
                        lasted,
                    )
                return ending
            try:
                daemon = _Leg(
                    "this machine's terminal daemon", await self._open_daemon()
                )
            except OSError as error:
                message = (
                    "cannot reach this machine's terminal daemon (luxd-pty)"
                    f" at {self._upstream_path}: {error}"
                )
                self._daemon_failures.report(message, "terminal tunnel: %s", message)
                return "failed"
            legs.append(daemon)
            self._daemon_failures.recovered()
            await daemon.send(first)
            await self._exchange(display, daemon)
            return "used"
        finally:
            await asyncio.gather(*(leg.close() for leg in legs))

    async def _open_daemon(self) -> UnixTerminalStream:
        """Connect to this user's terminal daemon."""
        reader, writer = await asyncio.open_unix_connection(
            self._upstream_path, limit=_CHUNK_SIZE
        )
        try:
            self._authenticate(writer)
        except BaseException:
            writer.close()
            raise
        return UnixTerminalStream(reader, writer)

    async def _offer(self) -> _Leg:
        """Dial the Display and read its acceptance of this terminal connection."""
        sock = await self._dial()
        stream = _Leg(self._display_name, await self._display_stream(sock))
        try:
            async with asyncio.timeout(_DIAL_TIMEOUT):
                header = await self._read_exactly(stream, HEADER_SIZE)
                (length,) = struct.unpack(HEADER_FORMAT, header)
                if length > _ACCEPT_LIMIT:
                    msg = f"{stream.side} did not accept the terminal stream"
                    raise ValueError(msg)
                reply = await self._read_exactly(stream, length)
            if json.loads(reply).get("type") != "accepted":
                raise ValueError(f"{stream.side} refused the terminal stream")
        except BaseException:
            await stream.close()
            raise
        return stream

    @classmethod
    async def _display_stream(cls, sock: socket.socket) -> TerminalStream:
        if isinstance(sock, ssl.SSLSocket):
            return TlsTerminalStream(sock)
        sock.settimeout(0.0)
        try:
            reader, writer = await asyncio.open_unix_connection(
                sock=sock, limit=_CHUNK_SIZE
            )
        except BaseException:
            sock.close()
            raise
        try:
            cls._authenticate(writer)
        except BaseException:
            writer.close()
            raise
        return UnixTerminalStream(reader, writer)

    @staticmethod
    async def _read_exactly(stream: _Leg, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            chunk = await stream.read(size - len(data))
            if not chunk:
                msg = f"{stream.side} closed before accepting the terminal stream"
                raise EOFError(msg)
            data.extend(chunk)
        return bytes(data)

    async def _dial(self) -> socket.socket:
        """Dial on a daemon thread so machine name lookup cannot block shutdown.

        Process exit must not wait for the lookup either.
        """
        loop = asyncio.get_running_loop()
        dialled: asyncio.Future[socket.socket] = loop.create_future()
        threading.Thread(
            target=self._dial_into,
            args=(loop, dialled),
            name="terminal-tunnel-dial",
            daemon=True,
        ).start()
        return await dialled

    def _dial_into(
        self,
        loop: asyncio.AbstractEventLoop,
        dialled: asyncio.Future[socket.socket],
    ) -> None:
        try:
            result = self._dialer.dial(_DIAL_TIMEOUT)
            self._display_name = f"the Display at {result.endpoint}"
            sock = result.sock
        except (OSError, ValueError, RuntimeError) as error:
            with suppress(RuntimeError):  # the loop has closed
                loop.call_soon_threadsafe(self._settle, dialled, None, error)
            return
        try:
            loop.call_soon_threadsafe(self._settle, dialled, sock, None)
        except RuntimeError:  # the loop has closed
            sock.close()

    @staticmethod
    def _settle(
        dialled: asyncio.Future[socket.socket],
        sock: socket.socket | None,
        error: Exception | None,
    ) -> None:
        """Deliver a dial's outcome, closing a socket nobody waits for any more."""
        if dialled.cancelled():
            if sock is not None:
                sock.close()
        elif sock is not None:
            dialled.set_result(sock)
        elif error is not None:
            dialled.set_exception(error)

    @staticmethod
    def _authenticate(writer: asyncio.StreamWriter) -> None:
        peer = cast("socket.socket", writer.get_extra_info("socket"))
        PeerCredentials.require_same_user(peer)

    async def _exchange(self, display: _Leg, daemon: _Leg) -> None:
        """Pipe both ways until one side ends, reporting the first that failed."""
        pumps = (
            asyncio.create_task(display.pipe_to(daemon)),
            asyncio.create_task(daemon.pipe_to(display)),
        )
        ended: list[asyncio.Task[None]] = []  # in the order they ended
        for pump in pumps:
            pump.add_done_callback(ended.append)
        try:
            await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for pump in pumps:
                pump.cancel()
            await asyncio.gather(*pumps, return_exceptions=True)
            # What the other leg says as a result of the first is the same event.
            failures = (pump.exception() for pump in ended if not pump.cancelled())
            self._report_ending(next(filter(None, failures), None))

    def _report_ending(self, failure: BaseException | None) -> None:  # None: normal
        match failure:
            case None:
                return
            case _LegLostError():
                self._endings.report(failure.ending, "%s", failure.ending)
            case _:
                message = str(failure)
                self._link_failures.report(message, "terminal tunnel: %s", message)
