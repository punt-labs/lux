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
from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.session_requests import KillRequest, ListRequest

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.stream.control import ControlRequest

logger = logging.getLogger(__name__)

_REQUEST_ID = 2  # the daemon exchange is one hello (id 1) and one request


class TerminalRequests:
    """Answer ``terminal`` requests by asking the local daemon."""

    SERVICE: ClassVar[str] = "terminal"
    NEW_FIELDS: ClassVar[frozenset[str]] = frozenset(
        {"label", "launcher", "token", "cols", "rows"}
    )

    _exchange: DaemonExchange

    def __new__(cls, exchange: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._exchange = exchange
        return self

    @classmethod
    def local(cls) -> Self:
        """Serve the daemon this machine's helper was started beside."""
        return cls(DaemonExchange.local())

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
                "not_found", f"this helper does not serve {service}"
            )
        request = self._request(operation, payload)
        return self._ask(request)

    def _request(self, operation: str, payload: Mapping[str, object]) -> ControlRequest:
        try:
            if operation == "new":
                return self._new(payload)
            if operation == "ls":
                if payload:
                    raise ControlError(f"ls: unexpected fields {sorted(payload)}")
                return ListRequest(_REQUEST_ID)
            if operation == "kill":
                return KillRequest.from_dict(
                    {"id": _REQUEST_ID, "op": "kill", "session": payload.get("session")}
                    | self._extra(payload, {"session"})
                )
        except ControlError as error:
            raise RequestRefusedError("invalid_request", str(error)) from error
        raise RequestRefusedError(
            "not_found", f"terminal does not serve the operation {operation!r}"
        )

    def _new(self, payload: Mapping[str, object]) -> NewRequest:
        unknown = set(payload) - self.NEW_FIELDS
        if unknown:
            raise ControlError(f"new: unexpected fields {sorted(unknown)}")
        defaults: dict[str, object] = {
            "id": _REQUEST_ID,
            "op": "new",
            "label": "",
            "launcher": "",
            "cols": 80,
            "rows": 24,
            "token": "",
        }
        return NewRequest.from_dict(defaults | dict(payload))

    @staticmethod
    def _extra(payload: Mapping[str, object], allowed: set[str]) -> dict[str, object]:
        """Carry unexpected fields through so the request type refuses them."""
        return {key: value for key, value in payload.items() if key not in allowed}

    def _ask(self, request: ControlRequest) -> Mapping[str, object]:
        try:
            return self._exchange.ask(request).result
        except SessionRefusedError as refusal:
            raise RequestRefusedError(refusal.code, str(refusal)) from refusal
        except OSError as error:
            logger.warning("terminal request could not reach luxd-pty: %s", error)
            raise RequestRefusedError(
                "fault", f"luxd-pty could not be reached: {type(error).__name__}"
            ) from error
