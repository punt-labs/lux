"""The production HTTP transport: one loopback round-trip to luxd.

The one shipped implementation of the :mod:`punt_lux.client.rest_transport` contract, in
its own module so the urllib socket work stays out of the contract and client.
"""

from __future__ import annotations

import http.client
from typing import TYPE_CHECKING, Self, final

from punt_lux.client.rest_loopback_failure import LoopbackFailure
from punt_lux.client.rest_transport import HttpResponse, HubUnavailableError
from punt_lux.kernel.hub_paths import HubPaths

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.client.rest_http_call import HttpCall

__all__ = ["LoopbackTransport"]


@final
class LoopbackTransport:
    """The production transport: one loopback HTTP round-trip.

    A non-2xx reply from a reachable luxd is a result — status and body in an
    :class:`HttpResponse`; only an unreachable or stalled luxd raises
    :class:`HubUnavailableError`, whose message
    :class:`~punt_lux.client.rest_loopback_failure.LoopbackFailure` writes. There is
    no retry.
    """

    _port: int
    _published: Callable[[], int | None]  # None: the Hub has published no port
    _timeout: float
    __slots__ = ("_port", "_published", "_timeout")

    def __new__(
        cls,
        port: int,
        timeout: float,
        published: Callable[[], int | None] = lambda: None,
    ) -> Self:
        """Bind to ``port``, or to the one ``published`` reports before each request.

        A restarted Hub may listen elsewhere, and a client can outlive it.
        """
        self = super().__new__(cls)
        self._port = port
        self._published = published
        self._timeout = timeout
        return self

    @classmethod
    def published(cls, timeout: float) -> Self:
        """Follow the port the local Hub publishes across restarts."""
        paths = HubPaths()
        port = paths.read_port()
        if port is None:
            raise HubUnavailableError(
                "luxd is not running. Run 'lux hub install' to register the service."
            )
        return cls(port, timeout, paths.read_port)

    def request(self, call: HttpCall) -> HttpResponse:
        """Send a request to the loopback Hub and read the response."""
        timeout = max(self._timeout, call.patience)
        self._port = self._published() or self._port
        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=timeout)
        try:
            headers = call.wire_headers()
            conn.request(call.method, call.path, body=call.body, headers=headers)
            response = conn.getresponse()
            return HttpResponse(status=response.status, body=response.read())
        except (OSError, http.client.HTTPException) as exc:
            raise LoopbackFailure(self._port, timeout).explain(exc) from exc
        finally:
            conn.close()
