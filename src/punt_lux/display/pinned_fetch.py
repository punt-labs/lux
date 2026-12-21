"""One HTTP GET that connects only to the public address it checked."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from typing import ClassVar, Self, final
from urllib.parse import urljoin, urlsplit

__all__ = ["PinnedFetch"]


@final
class PinnedFetch:
    """Fetch a URL, following a few redirects, from public addresses only.

    The host is resolved once per hop, every address must be public, and the
    connection goes to the address that was checked, so a DNS answer that
    changes between the check and the connect cannot reach a private service.
    Each redirect target is checked the same way.
    """

    _timeout: float
    _limit: int
    __slots__ = ("_limit", "_timeout")

    MAX_HOPS: ClassVar[int] = 3
    _REDIRECTS: ClassVar[frozenset[int]] = frozenset({301, 302, 303, 307, 308})

    def __new__(cls, *, timeout: float, limit: int) -> Self:
        self = super().__new__(cls)
        self._timeout = timeout
        self._limit = limit
        return self

    def get(self, url: str) -> bytes:
        """Return the body at ``url`` or raise ``ValueError`` saying why not."""
        for _hop in range(self.MAX_HOPS + 1):
            reply = self._once(url)
            if reply.status in self._REDIRECTS:
                place = reply.getheader("Location")
                if not place:
                    msg = "redirect without a location"
                    raise ValueError(msg)
                url = urljoin(url, place)
                reply.close()
                continue
            if reply.status != http.HTTPStatus.OK:
                msg = f"the server answered {reply.status}"
                raise ValueError(msg)
            data = reply.read(self._limit + 1)
            if len(data) > self._limit:
                msg = "image is too large"
                raise ValueError(msg)
            return data
        msg = "too many redirects"
        raise ValueError(msg)

    def _once(self, url: str) -> http.client.HTTPResponse:
        """Send one GET to the checked address and return the unread reply."""
        parts = urlsplit(url)
        host = parts.hostname
        if parts.scheme not in ("http", "https") or not host:
            msg = "only http and https image URLs are fetched"
            raise ValueError(msg)
        is_tls = parts.scheme == "https"
        port = parts.port or (443 if is_tls else 80)
        sock = socket.create_connection(
            (self._public_address(host, port), port), self._timeout
        )
        connection: http.client.HTTPConnection
        if is_tls:
            connection = http.client.HTTPSConnection(host, port, timeout=self._timeout)
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        else:
            connection = http.client.HTTPConnection(host, port, timeout=self._timeout)
        # The connection reuses a socket it is handed instead of resolving the
        # host name again, so it talks to the address that was checked.
        connection.sock = sock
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
