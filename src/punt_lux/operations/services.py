"""ServiceOperations — register a service, list who serves, relay a request.

A provider client registers the service it serves; the Hub finds the connection
serving ``(service, host)``, sends it a typed request over its listen leg and
waits for the one outcome (DES-107). Every outcome has one error code, so a caller
can tell whether the request ran: no provider, a busy provider, a refusal, a
deadline and a lost session are five different answers.

The Hub holds no state of the served service: it keeps the registrations and the
pending calls, and the provider answers for everything else.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

from punt_lux.hub.call_outcomes import (
    Lost,
    ProviderBusyError,
    Refused,
    Replied,
)
from punt_lux.hub.files_maintenance import FilesListener
from punt_lux.hub.service_registry import ServiceKey
from punt_lux.kernel.local_host import LocalHost
from punt_lux.kernel.peer_text import PeerText
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.files_requests import OpenFilesRequest
from punt_lux.wire.operations.menu_results import Ok
from punt_lux.wire.operations.service_results import (
    RelayReply,
    ServiceEntry,
    ServiceList,
)

if TYPE_CHECKING:
    from punt_lux.hub.call_outcomes import CallOutcome
    from punt_lux.hub.client_calls import PendingCall
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.service_directory import ServiceRegistration
    from punt_lux.operations.room_requests import RoomAccess, RoomRequest
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.service_requests import (
        RegisterServiceRequest,
        RelayRequest,
    )

__all__ = ["RelayLeg", "ServiceOperations"]

_LINE_LIMIT = 256  # a provider chose this text; the Hub bounds it for every door


def _line(text: str) -> str:
    """Return ``text`` as one escaped line of at most ``_LINE_LIMIT`` characters."""
    return PeerText(text).line(_LINE_LIMIT)


@runtime_checkable
class RelayLeg(Protocol):
    """A listen leg that can send a typed request to its client."""

    def relay(
        self,
        service: str,
        operation: str,
        payload: dict[str, object],
        *,
        origin: str,
    ) -> PendingCall:
        """Send the request and return the call to await."""
        ...


@final
class ServiceOperations:
    """Register services and relay typed requests to the clients that serve them."""

    _lifecycle: ClientLifecycle
    _clients: HubClientRegistry
    _rooms: RoomAccess | None
    __slots__ = ("_clients", "_lifecycle", "_rooms")

    def __new__(
        cls,
        lifecycle: ClientLifecycle,
        clients: HubClientRegistry,
        rooms: RoomAccess | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._lifecycle = lifecycle
        self._clients = clients
        self._rooms = rooms
        return self

    def register_service(
        self, request: RegisterServiceRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Register the service the caller serves, or return why not."""
        if isinstance(request, OpError):
            return request
        with self._lifecycle.exclusive():
            refusal = self._registration_refusal(request.service, scope)
            if refusal is not None:
                return refusal
            outcome = self._lifecycle.register_service(
                scope.connection_id, request.service, scope.client_host
            )
        return self._registered(request.service, outcome)

    def _registration_refusal(self, service: str, scope: Scope) -> OpError | None:
        """Reserve the maintenance key and limit its holder to serving Files."""
        registered = self._lifecycle.services()
        private = ServiceKey("files.maintenance", LocalHost.name())
        provider = (
            bool(scope.files_session) or (private, scope.connection_id) in registered
        )
        if service == private.service or (provider and service != "files"):
            return OpError(code="rejected", reason="Private listener registration")
        if service == "files":
            return self._files_refusal(private, scope, provider=provider)
        return None

    def _files_refusal(
        self, private: ServiceKey, scope: Scope, *, provider: bool
    ) -> OpError | None:
        """Authenticate against the same socket while its slot is locked."""
        if scope.provenance == "in_process" and not provider:
            return None
        leg = self._lifecycle.service_leg(private)
        if isinstance(leg, FilesListener) and leg.authenticates_files(
            scope.connection_id, scope.files_session
        ):
            return None
        return OpError(code="rejected", reason="Files provider unavailable")

    @staticmethod
    def _registered(service: str, outcome: ServiceRegistration) -> Ok | OpError:
        """Translate the registry's decision into the service operation result."""
        if outcome == "registered":
            return Ok()
        if outcome == "held":
            return OpError(
                code="rejected",
                reason=f"another client already serves {service!r} here; "
                "it is released when that client disconnects or its lease lapses",
                retryable=True,
            )
        if outcome == "superseded":
            return OpError(
                code="push_required",
                reason="this connection holds no listen leg, so a request could "
                "never reach it; register from a connection holding luxd's /ws leg",
            )
        return OpError.identification_required(
            "declare an identity to register the service this client serves"
        )

    def list_services(self, *, scope: Scope) -> ServiceList:
        """Return every registration, ordered by service then host."""
        self._lifecycle.contact(scope)
        registrations = self._lifecycle.services()
        private = ServiceKey("files.maintenance", LocalHost.name())
        provider = (private, scope.connection_id) in registrations
        return ServiceList(
            services=[
                ServiceEntry(service=key.service, host=key.host)
                for key, owner in registrations
                if key.service != private.service
                and (not provider or owner == scope.connection_id)
            ]
        )

    def relay(
        self,
        request: RelayRequest | OpError,
        *,
        scope: Scope,
    ) -> RelayReply | OpError:
        """Relay ``request`` to the provider of its service and return its reply.

        Blocks the calling thread for at most the call deadline, as a callback
        registration blocks for the store lock; callers run it off the event loop.
        """
        if isinstance(request, OpError):
            return request
        self._lifecycle.contact(scope)
        if self._clients.identity_of(scope.connection_id) is None:
            if self._rooms and request.service == OpenFilesRequest.SERVICE:
                return OpError.identification_required(
                    "call session_identify first to open a path in Files"
                )
            return OpError.identification_required(
                "call session_identify first: a request to a service needs a "
                "declared identity"
            )
        if request.service != OpenFilesRequest.SERVICE:
            return self._relay(request, scope, None)
        # A plain open would look like the provider refreshing its own window.
        if self._rooms is None or request.operation != OpenFilesRequest.OPERATION:
            return OpError(code="rejected", reason="Files authorization required")
        ticket = self._rooms.begin(scope)
        if isinstance(ticket, OpError):
            return ticket
        try:
            reply = self._relay(request, scope, ticket)
            return ticket.commit(ticket.request_id, lambda: reply)
        finally:
            self._rooms.retire(ticket)

    def _relay(
        self, request: RelayRequest, scope: Scope, files: RoomRequest | None
    ) -> RelayReply | OpError:
        host = request.host if request.host is not None else LocalHost.name()
        key = ServiceKey(request.service, host)
        try:
            call = self._send(key, request, scope, files)
        except ProviderBusyError:
            return OpError(
                code="rejected",
                reason=f"provider busy: {self._described(key)}",
                retryable=True,
            )
        return call if isinstance(call, OpError) else self._result_of(call.wait(), key)

    def _send(
        self,
        key: ServiceKey,
        request: RelayRequest,
        scope: Scope,
        files: RoomRequest | None,
    ) -> PendingCall | OpError:
        with self._lifecycle.exclusive():
            leg = self._leg_serving(key)
            if leg is None:
                return self._unavailable(key)
            if files is None:
                return leg.relay(
                    request.service,
                    request.operation,
                    request.payload,
                    origin=scope.origin.session,
                )
            provider = dict(self._lifecycle.services()).get(key)
            if provider is None:
                return self._unavailable(key)
            payload = {**request.payload, "files_permit": files.request_id.hex}
            return files.dispatch(
                provider,
                lambda: leg.relay(
                    request.service, "open_scoped", payload, origin=scope.origin.session
                ),
            )

    def _leg_serving(self, key: ServiceKey) -> RelayLeg | None:
        leg = self._lifecycle.service_leg(key)
        return leg if isinstance(leg, RelayLeg) else None

    def _unavailable(self, key: ServiceKey) -> OpError:
        hosts = self._lifecycle.hosts_serving(key.service)
        answering = ", ".join(hosts) if hosts else "none"
        return OpError(
            code="provider_unavailable",
            reason=_line(
                f"no client serves {key.service!r} on {key.host!r}; "
                f"hosts that answer: {answering}"
            ),
        )

    def _result_of(self, outcome: CallOutcome, key: ServiceKey) -> RelayReply | OpError:
        """Map a call's one outcome to its reply or its error code."""
        if isinstance(outcome, Replied):
            return RelayReply(payload=outcome.payload)
        if isinstance(outcome, Refused):
            return OpError(
                code=outcome.code,
                reason=_line(outcome.reason),
                retryable=outcome.retryable,
            )
        if isinstance(outcome, Lost):
            return OpError(
                code="provider_lost",
                reason=f"{self._described(key)} was lost before it answered",
            )
        return OpError(
            code="timeout",
            reason=f"{self._described(key)} did not answer in time",
        )

    @staticmethod
    def _described(key: ServiceKey) -> str:
        return _line(f"{key.service} on {key.host}")
