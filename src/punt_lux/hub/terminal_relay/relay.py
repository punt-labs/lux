"""SPIKE (throwaway): a byte relay inside the Hub's event loop.

The Display leg (Unix, or TCP with TLS) accepts a viewer; for each viewer the
relay dials luxd-pty's Unix socket (the daemon leg) and copies bytes both ways.
The stream protocol (frames, credit windows, snapshot, ACK) is untouched: the
relay never parses it, so the credit window still runs end to end.
Back-pressure is asyncio's: ``drain()`` blocks the pump when the peer's write
buffer passes its high-water mark, so Hub memory per connection is bounded by
the two write-buffer limits plus the reader limit.
"""

from __future__ import annotations

import asyncio
import logging
import os
import ssl
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

logger = logging.getLogger(__name__)

# LUX_SPIKE_RELAY_BUF shrinks both the read size and the write high-water mark.
CHUNK = int(os.environ.get("LUX_SPIKE_RELAY_BUF", 256 * 1024))
WRITE_HIGH_WATER = CHUNK


@dataclass(frozen=True, slots=True)
class RelayConfig:
    upstream: Path  # luxd-pty socket
    listen_unix: Path | None = None
    listen_tcp: tuple[str, int] | None = None
    tls_cert: Path | None = None
    tls_key: Path | None = None

    @classmethod
    def from_env(cls, prefix: str = "LUX_SPIKE_RELAY") -> Self | None:
        upstream = os.environ.get(f"{prefix}_UPSTREAM")
        if not upstream:
            return None
        unix = os.environ.get(f"{prefix}_UNIX")
        tcp = os.environ.get(f"{prefix}_TCP")  # host:port
        host, _, port = (tcp or "").partition(":")
        cert = os.environ.get("LUX_SPIKE_RELAY_CERT")
        key = os.environ.get("LUX_SPIKE_RELAY_KEY")
        return cls(
            upstream=Path(upstream),
            listen_unix=Path(unix) if unix else None,
            listen_tcp=(host, int(port)) if tcp else None,
            tls_cert=Path(cert) if cert else None,
            tls_key=Path(key) if key else None,
        )


@dataclass(slots=True)
class RelayStats:
    connections: int = 0
    bytes_up: int = 0  # Display -> daemon
    bytes_down: int = 0  # daemon -> Display
    max_buffered: int = 0  # worst sum of the two write buffers seen
    live: int = 0
    samples: list[int] = field(default_factory=list)


class TerminalRelay:
    _config: RelayConfig
    _stats: RelayStats
    _servers: list[asyncio.Server]

    def __new__(cls, config: RelayConfig) -> Self:
        self = super().__new__(cls)
        self._config = config
        self._stats = RelayStats()
        self._servers = []
        return self

    @property
    def stats(self) -> RelayStats:
        return self._stats

    async def start(self) -> None:
        cfg = self._config
        if cfg.listen_unix is not None:
            cfg.listen_unix.parent.mkdir(parents=True, exist_ok=True)
            cfg.listen_unix.unlink(missing_ok=True)
            server = await asyncio.start_unix_server(
                self._serve, path=str(cfg.listen_unix), limit=CHUNK
            )
            cfg.listen_unix.chmod(0o600)
            self._servers.append(server)
        if cfg.listen_tcp is not None:
            host, port = cfg.listen_tcp
            context = None
            if cfg.tls_cert is not None and cfg.tls_key is not None:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(cfg.tls_cert, cfg.tls_key)
            server = await asyncio.start_server(
                self._serve, host, port, ssl=context, limit=CHUNK
            )
            self._servers.append(server)
        logger.info("terminal relay (spike) listening for %s", cfg.upstream)

    async def stop(self) -> None:
        for server in self._servers:
            server.close()
        for server in self._servers:
            await server.wait_closed()
        self._servers.clear()

    async def _serve(
        self, display_r: asyncio.StreamReader, display_w: asyncio.StreamWriter
    ) -> None:
        stats = self._stats
        try:
            daemon_r, daemon_w = await asyncio.open_unix_connection(
                str(self._config.upstream), limit=CHUNK
            )
        except OSError:
            logger.exception("terminal relay: cannot dial luxd-pty")
            display_w.close()
            return
        for w in (display_w, daemon_w):
            w.transport.set_write_buffer_limits(high=WRITE_HIGH_WATER)
        stats.connections += 1
        stats.live += 1
        up = asyncio.create_task(self._pump(display_r, daemon_w, display_w, True))
        down = asyncio.create_task(self._pump(daemon_r, display_w, daemon_w, False))
        try:
            await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (up, down):
                task.cancel()
            for w in (display_w, daemon_w):
                w.close()
            stats.live -= 1

    async def _pump(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        other: asyncio.StreamWriter,
        is_up: bool,
    ) -> None:
        stats = self._stats
        try:
            while data := await reader.read(CHUNK):
                writer.write(data)
                if is_up:
                    stats.bytes_up += len(data)
                else:
                    stats.bytes_down += len(data)
                buffered = (
                    writer.transport.get_write_buffer_size()
                    + other.transport.get_write_buffer_size()
                    + len(reader._buffer)  # type: ignore[attr-defined]
                )
                stats.max_buffered = max(stats.max_buffered, buffered)
                await writer.drain()
        except (ConnectionError, OSError, asyncio.IncompleteReadError):
            pass
