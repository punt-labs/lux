"""One TLS stream; only the mesh protocol can use this socket."""

from __future__ import annotations

import asyncio
import socket
import ssl
from dataclasses import dataclass
from typing import Self, final

from cryptography import x509

from punt_lux.hub.mesh.link.identity import MeshCredentials, Peer
from punt_lux.trust.tcp_liveness import TcpLiveness
from punt_lux.wire.mesh.framing import RoomFrame
from punt_lux.wire.mesh.hello import RoomHello


@final
@dataclass(frozen=True, slots=True)
class Channel:
    """TLS streams and the credentials under which they were established."""

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    credentials: MeshCredentials
    generation: tuple[int, ...]
    expiry: float

    @classmethod
    async def open(
        cls,
        sock: socket.socket,
        local: Peer,
        material: MeshCredentials,
        target: Peer | None,
    ) -> Self:
        """Upgrade an accepted socket or connect to the pinned numeric endpoint."""
        generation = material.generation()
        context, expiry = await asyncio.to_thread(
            material.load, local, outbound=target is not None
        )
        TcpLiveness().apply(sock)
        if target is None:
            reader, writer = await cls._accept(sock, context)
        else:
            await asyncio.get_running_loop().sock_connect(
                sock, (target.host, target.port)
            )
            reader, writer = await asyncio.open_connection(
                sock=sock, ssl=context, server_hostname=target.hostname, limit=16384
            )
        channel = cls(reader, writer, material, generation, expiry)
        if channel.tls.selected_alpn_protocol() != "lux-room/1":
            channel.abort()
            raise ValueError("missing Room protocol negotiation")
        return channel

    @staticmethod
    async def _accept(
        sock: socket.socket, context: ssl.SSLContext
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader(limit=16384)
        protocol = asyncio.StreamReaderProtocol(reader)
        transport, _ = await loop.connect_accepted_socket(
            lambda: protocol, sock, ssl=context
        )
        return reader, asyncio.StreamWriter(transport, protocol, reader, loop)

    @property
    def tls(self) -> ssl.SSLObject:
        """Return the native TLS state for this connection."""
        obj = self.writer.get_extra_info("ssl_object")
        if not isinstance(obj, ssl.SSLObject):
            raise ValueError("Room channel requires TLS")
        return obj

    def verify(self, peer: Peer) -> float:
        """Pin the authenticated chain's leaf and bound the session lifetime."""
        chain = [
            x509.load_der_x509_certificate(der) for der in self.tls.get_verified_chain()
        ]
        if not chain:
            raise ValueError("missing verified certificate")
        peer.verify(chain[0])
        return min(
            self.expiry, *(cert.not_valid_after_utc.timestamp() for cert in chain)
        )

    async def read(self, limit: int = RoomFrame.LIMIT) -> bytes:
        """Read one bounded message with a validated prefix."""
        length = RoomFrame.length(await self.reader.readexactly(4))
        if length > limit:
            raise ValueError("frame exceeds handshake limit")
        return await self.reader.readexactly(length)

    async def hello(self) -> RoomHello:
        """Receive a greeting with a smaller allocation budget."""
        return RoomHello.decode(await self.read(RoomHello.LIMIT))

    async def write(self, body: bytes) -> None:
        """Enqueue one complete frame and apply stream backpressure."""
        self.writer.write(RoomFrame(body).encode())
        async with asyncio.timeout(31):
            await self.writer.drain()

    def abort(self) -> None:
        """Discard pending writes immediately, including on withdrawal."""
        self.writer.transport.abort()
