"""Say which party failed when a loopback request to luxd did not complete."""

from __future__ import annotations

import http.client
import socket
import time
from dataclasses import dataclass
from typing import Self, final

from pydantic import TypeAdapter, ValidationError

from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.operations.display_link import (
    DisconnectedLinkState,
    DisplayLinkState,
)

__all__ = ["LoopbackFailure"]

# Short, so a command that timed out at its own limit takes about that limit in all.
_PROBE_SECONDS = 0.5
_LINK_STATE: TypeAdapter[DisplayLinkState] = TypeAdapter(DisplayLinkState)
_LOG = "~/.punt-labs/lux/logs/lux.log"


@dataclass(frozen=True, slots=True)
class _Where:
    """The port asked, the request's timeout, and what the request raised."""

    port: int
    timeout: float
    cause: Exception


@dataclass(frozen=True, slots=True)
class _Linked:
    """luxd answered its link route with a state it could be read."""

    state: DisplayLinkState

    def message(self, where: _Where) -> str:
        if isinstance(self.state, DisconnectedLinkState):
            return (
                f"luxd is running on port {where.port} but the Display is not "
                f"answering — no reply within {where.timeout:g}s"
            )
        return (
            f"luxd is running on port {where.port} and reports its display link up, "
            f"but this request did not answer within {where.timeout:g}s"
        )


@dataclass(frozen=True, slots=True)
class _Status:
    """luxd answered its link route with an HTTP error."""

    code: int

    def message(self, where: _Where) -> str:
        return f"luxd answered /display/link on port {where.port} with HTTP {self.code}"


@dataclass(frozen=True, slots=True)
class _Unreadable:
    """luxd answered its link route with a body this client cannot read."""

    def message(self, where: _Where) -> str:
        return (
            f"luxd answered /display/link on port {where.port} with a body this client "
            "cannot read; client and luxd versions may differ"
        )


@dataclass(frozen=True, slots=True)
class _Stalled:
    """luxd did not serve the probe: it never accepted, or never answered."""

    accepted: bool

    def message(self, where: _Where) -> str:
        if self.accepted:
            return (
                f"luxd accepted the connection on port {where.port} but answered "
                "neither the request nor a status probe; luxd is stalled"
            )
        return (
            f"luxd did not accept a connection on port {where.port} within "
            f"{min(where.timeout, _PROBE_SECONDS):g}s; luxd is stalled"
        )


@dataclass(frozen=True, slots=True)
class _Dropped:
    """luxd accepted a connection and closed it without a reply."""

    def message(self, where: _Where) -> str:
        return (
            f"luxd on port {where.port} closed the connection without replying; "
            f"see {_LOG}"
        )


@dataclass(frozen=True, slots=True)
class _Malformed:
    """luxd answered, and what it sent is not HTTP this client can read."""

    reason: Exception

    def message(self, where: _Where) -> str:
        return f"luxd on port {where.port} sent a malformed reply: {self.reason}"


@dataclass(frozen=True, slots=True)
class _Unreachable:
    """Nothing answered at the port at all; ``reason`` is what said so."""

    reason: Exception

    def message(self, where: _Where) -> str:
        return f"luxd is not reachable on port {where.port} — {self.reason}"


type _Outcome = (
    _Linked | _Status | _Unreadable | _Stalled | _Dropped | _Malformed | _Unreachable
)


@final
class LoopbackFailure:
    """Explain a failed request: luxd down, stalled, closing, or the Display silent.

    Only a timeout is ambiguous. luxd's own ``/display/link`` route never waits on
    the Display, so what it answers decides which party is silent. A request luxd
    accepted and then dropped, without a reply, says so and points at its log.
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
        where = _Where(self._port, self._timeout, exc)
        return HubUnavailableError(self._outcome(exc).message(where))

    def _outcome(self, exc: Exception) -> _Outcome:
        if isinstance(exc, TimeoutError):
            return self._probe()
        if isinstance(
            exc,
            http.client.RemoteDisconnected | ConnectionResetError | BrokenPipeError,
        ):
            return _Dropped()
        if isinstance(exc, http.client.HTTPException):
            return _Malformed(exc)
        return _Unreachable(exc)

    @staticmethod
    def _within(sock: socket.socket, deadline: float) -> None:
        """Limit the socket's next wait to what is left of the one budget."""
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("probe budget spent")
        sock.settimeout(left)

    @classmethod
    def _read_within(
        cls,
        response: http.client.HTTPResponse,
        sock: socket.socket,
        deadline: float,
    ) -> bytes:
        """Read the body one wait at a time, each limited by the budget that is left."""
        parts: list[bytes] = []
        while True:
            cls._within(sock, deadline)
            chunk = response.read1(65536)
            if not chunk:
                return b"".join(parts)
            parts.append(chunk)

    def _probe(self) -> _Outcome:
        """Ask luxd's display-link route what it makes of the Display."""
        bound = min(self._timeout, _PROBE_SECONDS)
        deadline = time.monotonic() + bound
        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=bound)
        try:
            conn.connect()
        except TimeoutError:
            return _Stalled(accepted=False)
        except OSError as exc:
            return _Unreachable(exc)
        try:
            # Each socket wait is bounded by what is left of the one budget, so a
            # reply that dribbles in cannot stretch the probe past its bound.
            sock = conn.sock  # kept: the connection lets go of it once a reply is read
            if sock is None:
                return _Unreachable(ConnectionError("probe connection has no socket"))
            self._within(sock, deadline)
            conn.request("GET", "/display/link")
            self._within(sock, deadline)
            response = conn.getresponse()
            body = self._read_within(response, sock, deadline)
            if response.status != 200:
                return _Status(response.status)
            return _Linked(_LINK_STATE.validate_json(body))
        except ValidationError:
            return _Unreadable()
        except TimeoutError:
            return _Stalled(accepted=True)
        except (
            http.client.RemoteDisconnected,
            ConnectionResetError,
            BrokenPipeError,
        ):
            return _Dropped()
        except http.client.HTTPException as exc:
            return _Malformed(exc)
        except OSError as exc:
            return _Unreachable(exc)
        finally:
            conn.close()
