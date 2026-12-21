"""One HTTP GET that connects only to the public address it checked."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from typing import ClassVar, Self, final
from urllib.parse import urljoin, urlsplit

__all__ = ["PinnedFetch"]


@dataclass(frozen=True, slots=True)
class _Limits:
    """How long one socket operation, the whole fetch, and the body may take or be."""

    timeout: float
    total: float
    size: int


@final
class PinnedFetch:
    """Fetch a URL, following a few redirects, from public addresses only.

    The host is resolved once per hop, every address must be public, and the
    connection goes to the address that was checked, so a DNS answer that
    changes between the check and the connect cannot reach a private service.
    Each redirect target is checked the same way.
    """

    _limits: _Limits
    __slots__ = ("_limits",)

    MAX_HOPS: ClassVar[int] = 3
    CHUNK: ClassVar[int] = 64 * 1024
    _REDIRECTS: ClassVar[frozenset[int]] = frozenset({301, 302, 303, 307, 308})

    def __new__(cls, *, timeout: float, total: float, limit: int) -> Self:
        self = super().__new__(cls)
        self._limits = _Limits(timeout=timeout, total=total, size=limit)
        return self

    def get(self, url: str) -> bytes:
        """Return the body at ``url`` or raise ``ValueError`` saying why not.

        The whole fetch, redirects and body together, must end within
        ``total`` seconds; a server that drips bytes is dropped at the deadline.
        """
        deadline = time.monotonic() + self._limits.total
        for _hop in range(self.MAX_HOPS + 1):
            connection = self._connect(url, deadline)
            try:
                reply = self._reply(connection, url)
                if reply.status in self._REDIRECTS:
                    url = urljoin(url, self._location(reply))
                    continue
                if reply.status != http.HTTPStatus.OK:
                    msg = f"the server answered {reply.status}"
                    raise ValueError(msg)
                return self._body(connection, reply, deadline)
            finally:
                connection.close()
        msg = "too many redirects"
        raise ValueError(msg)

    @staticmethod
    def _location(reply: http.client.HTTPResponse) -> str:
        place = reply.getheader("Location")
        if not place:
            msg = "redirect without a location"
            raise ValueError(msg)
        return place

    def _body(
        self,
        connection: http.client.HTTPConnection,
        reply: http.client.HTTPResponse,
        deadline: float,
    ) -> bytes:
        """Read the body in chunks, each within what is left of the deadline."""
        chunks: list[bytes] = []
        size = 0
        while chunk := reply.read1(self.CHUNK):
            size += len(chunk)
            if size > self._limits.size:
                msg = "image is too large"
                raise ValueError(msg)
            chunks.append(chunk)
            self._arm(connection, deadline)
        return b"".join(chunks)

    def _arm(self, connection: http.client.HTTPConnection, deadline: float) -> None:
        """Limit the next socket operation to the time left, or fail if none is."""
        left = deadline - time.monotonic()
        if left <= 0 or connection.sock is None:
            msg = "the download took too long"
            raise ValueError(msg)
        connection.sock.settimeout(min(left, self._limits.timeout))

    def _connect(self, url: str, deadline: float) -> http.client.HTTPConnection:
        """Return a connection to the checked address of ``url``, not yet used."""
        parts = urlsplit(url)
        host = parts.hostname
        if parts.scheme not in ("http", "https") or not host:
            msg = "only http and https image URLs are fetched"
            raise ValueError(msg)
        is_tls = parts.scheme == "https"
        port = parts.port or (443 if is_tls else 80)
        sock = socket.create_connection(
            (self._public_address(host, port), port),
            min(self._limits.timeout, max(deadline - time.monotonic(), 0.001)),
        )
        connection: http.client.HTTPConnection
        if is_tls:
            connection = http.client.HTTPSConnection(
                host, port, timeout=self._limits.timeout
            )
            context = ssl.create_default_context()
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            sock = context.wrap_socket(sock, server_hostname=host)
        else:
            connection = http.client.HTTPConnection(
                host, port, timeout=self._limits.timeout
            )
        # The connection reuses a socket it is handed instead of resolving the
        # host name again, so it talks to the address that was checked.
        connection.sock = sock
        self._arm(connection, deadline)
        return connection

    @staticmethod
    def _reply(
        connection: http.client.HTTPConnection, url: str
    ) -> http.client.HTTPResponse:
        """Send one GET and return the reply, its body unread."""
        parts = urlsplit(url)
        target = parts.path or "/"
        if parts.query:
            target = f"{target}?{parts.query}"
        connection.request("GET", target, headers={"User-Agent": "lux-display"})
        return connection.getresponse()

    @staticmethod
    def _public_address(host: str, port: int) -> str:
        """Return one address of ``host``, raising unless every one is public."""
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = [str(info[4][0]) for info in infos]
        if not addresses or not all(
            ipaddress.ip_address(a).is_global for a in addresses
        ):
            msg = "image host is not a public address"
            raise ValueError(msg)
        return addresses[0]
