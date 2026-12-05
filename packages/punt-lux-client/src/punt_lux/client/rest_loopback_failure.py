"""Say which party failed when a loopback request to luxd did not complete."""

from __future__ import annotations

import http.client
from typing import Self, final

from pydantic import TypeAdapter, ValidationError

from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.operations.display_link import (
    DisconnectedLinkState,
    DisplayLinkState,
)

__all__ = ["LoopbackFailure"]

_PROBE_SECONDS = 1.0
_LINK_STATE: TypeAdapter[DisplayLinkState] = TypeAdapter(DisplayLinkState)


@final
class LoopbackFailure:
    """Explain a failed request: luxd unreachable, the Display silent, or a slow call.

    Only a timeout is ambiguous. luxd's own ``/display/link`` route never waits on
    the Display, so what it answers decides: nothing usable means luxd is the party
    not answering; a disconnected link means the Display is; a connected link means
    the request itself stalled.
    """

    _port: int
    _timeout: float
    __slots__ = ("_port", "_timeout")

    def __new__(cls, port: int, timeout: float) -> Self:
        self = super().__new__(cls)
        self._port = port
        self._timeout = timeout
        return self

    def explain(self, exc: Exception) -> HubUnavailableError:
        """Return the error that names the party that failed."""
        link = self._link() if isinstance(exc, TimeoutError) else None
        if link is None:
            return HubUnavailableError(
                f"luxd is not reachable on port {self._port} — {exc}"
            )
        if isinstance(link, DisconnectedLinkState):
            return HubUnavailableError(
                f"luxd is running on port {self._port} but the Display is not "
                f"answering — no reply within {self._timeout:g}s"
            )
        return HubUnavailableError(
            f"luxd is running on port {self._port} and reports its display link up, "
            f"but this request did not answer within {self._timeout:g}s"
        )

    def _link(self) -> DisplayLinkState | None:
        """Read luxd's display-link state; ``None`` when luxd gives no usable answer."""
        conn = http.client.HTTPConnection(
            "127.0.0.1", self._port, timeout=min(self._timeout, _PROBE_SECONDS)
        )
        try:
            conn.request("GET", "/display/link")
            response = conn.getresponse()
            body = response.read()
            if response.status != 200:
                return None
            return _LINK_STATE.validate_json(body)
        except (OSError, http.client.HTTPException, ValidationError):
            return None
        finally:
            conn.close()
