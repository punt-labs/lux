"""One explicit daemon identity backs menu registration, scenes and listen leg."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.client.hub_client import CallbackHandler, ConnectHandler, LuxHubClient
from punt_lux.wire.model.client_identity import ClientIdentity

if TYPE_CHECKING:
    from punt_lux.client.end_server import EndHandler
    from punt_lux.client.request_server import RequestHandler


class TerminalClients:
    _identity: ClientIdentity
    _ends: EndServer

    def __new__(cls, ends: EndServer) -> Self:
        """Serve window ends with ``ends`` on every client and listener built."""
        self = super().__new__(cls)
        self._identity = ClientIdentity.terminal_daemon(lease_ttl=30)
        self._ends = ends
        return self

    @classmethod
    def for_handler(cls, handler: EndHandler) -> Self:
        """Share one end server across every reconnect of the terminal owner."""
        return cls(EndServer(handler))

    def client(self) -> LuxClient:
        return LuxClient.for_identity(self._identity, ends=self._ends)

    def listener(
        self,
        callback: CallbackHandler,
        connected: ConnectHandler,
        requests: RequestHandler,
    ) -> LuxHubClient:
        return self.client().listener(
            on_callback=callback,
            on_connect=connected,
            on_event=self._ignore,
            on_request=requests,
            ends=self._ends,
        )

    @staticmethod
    def _ignore(_topic: str, _payload: object) -> None:
        """No topic subscriptions belong to this launcher."""
