"""The terminal helper's answers to requests the Hub relays to it (DES-107).

The helper serves the ``terminal`` service for its machine. It validates each
request again, whatever the front door did, then asks its own daemon, which stays
the authority for sessions, ids, labels and launchers. A request that starts a
terminal names a launcher and never carries a command line: an unknown field is
refused here as well as at the front door and in the daemon's own request type.

No rule here depends on who asked. Lux cannot tell a person's call from an agent's,
the Hub requires only that a caller has identified itself, and identity is declared
rather than proved (the same-user, loopback trust model). Each route is gated by
what it can do, not by its caller: a ``new`` names a launcher and nothing else, and
the daemon, not this helper, decides which launchers exist.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.client.request_server import RequestRefusedError
from punt_lux.pty.daemon_exchange import (
    DaemonExchange,
    RetryableRefusalError,
    SessionRefusedError,
)
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.session_requests import KillRequest, ListRequest

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.stream.control import ControlRequest

logger = logging.getLogger(__name__)

_REQUEST_ID = 2  # the daemon exchange is one hello (id 1) and one request
_ECHO_LIMIT = 64  # a caller's field or operation name, echoed in a refusal


def _echo(text: str) -> str:
    """Return ``text`` escaped to one printable line and cut to the echo limit."""
    return ascii(text)[:_ECHO_LIMIT]


class TerminalRequests:
    """Answer ``terminal`` requests by asking the local daemon."""

    SERVICE: ClassVar[str] = "terminal"
    NEW_FIELDS: ClassVar[frozenset[str]] = frozenset(
        {"label", "launcher", "token", "cols", "rows"}
    )
    KILL_FIELDS: ClassVar[frozenset[str]] = frozenset({"session"})

    _exchange: DaemonExchange

    def __new__(cls, exchange: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._exchange = exchange
        return self

    def serve(
        self, service: str, operation: str, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        """Answer one relayed request with the daemon's reply payload.

        Raises:
            RequestRefusedError: The request is not ours or not valid, the daemon
                refused it (with its own code), or the daemon could not be reached.
        """
        if service != self.SERVICE:
            raise RequestRefusedError(
                "not_found",
                f"this helper does not serve {_echo(service)}",
            )
        request = self._request(operation, payload)
        return self._ask(request)

    def _request(self, operation: str, payload: Mapping[str, object]) -> ControlRequest:
        try:
            if operation == "new":
                return self._new(payload)
            if operation == "ls":
                self._allow("ls", payload, frozenset())
                return ListRequest(_REQUEST_ID)
            if operation == "kill":
                self._allow("kill", payload, self.KILL_FIELDS)
                return KillRequest.from_dict(
                    {"id": _REQUEST_ID, "op": "kill", "session": payload.get("session")}
                )
        except ControlError as error:
            raise RequestRefusedError("invalid_request", str(error)) from error
        raise RequestRefusedError(
            "not_found",
            f"terminal does not serve the operation {_echo(operation)}",
        )

    def _new(self, payload: Mapping[str, object]) -> NewRequest:
        self._allow("new", payload, self.NEW_FIELDS)
        if not payload.get("token"):
            # A relay that times out is retried, and only a token makes the retry
            # return the first terminal instead of starting a second shell.
            raise ControlError("new: a retry token is required")
        defaults: dict[str, object] = {
            "id": _REQUEST_ID,
            "op": "new",
            "label": "",
            "launcher": "",
            "cols": 80,
            "rows": 24,
        }
        return NewRequest.from_dict(defaults | dict(payload))

    @staticmethod
    def _allow(
        operation: str, payload: Mapping[str, object], allowed: frozenset[str]
    ) -> None:
        """Refuse any field outside ``allowed``, echoing the names only in bounds."""
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise ControlError(
                f"{operation}: unexpected fields {_echo(', '.join(map(str, unknown)))}"
            )

    def _ask(self, request: ControlRequest) -> Mapping[str, object]:
        try:
            return self._exchange.ask(request).result
        except SessionRefusedError as refusal:
            raise RequestRefusedError.coded(
                refusal.code,
                str(refusal),
                retryable=isinstance(refusal, RetryableRefusalError),
            ) from refusal
        except OSError as error:
            logger.warning("terminal request could not reach luxd-pty: %s", error)
            raise RequestRefusedError.coded(
                "fault",
                f"luxd-pty could not be reached: {type(error).__name__}",
                retryable=True,
            ) from error
