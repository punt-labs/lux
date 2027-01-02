"""One explicit daemon identity backs menu registration, scenes and listen leg."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.client.hub_client import CallbackHandler, ConnectHandler, LuxHubClient
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.pty.maintenance_client import MaintenanceClient
from punt_lux.pty.session_launches import SessionLaunches
from punt_lux.wire.model.client_identity import ClientIdentity

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.client.end_server import EndServer
    from punt_lux.client.facade import LuxClient
    from punt_lux.client.request_server import RequestHandler


class TerminalClients:
    _launches: SessionLaunches
    _identity: ClientIdentity
    _ends: EndServer

    def __new__(cls, ends: EndServer, socket: Path) -> Self:
        """Speak for the terminal service listening on ``socket``.

        Window ends are served with ``ends`` on every client and listener built.
        """
        self = super().__new__(cls)
        # Resolved, so a symlinked home does not turn the default into another.
        listening = socket.resolve()
        default = listening == LuxHome.resolve().pty_socket.resolve()
        self._identity = ClientIdentity.terminal_daemon(
            lease_ttl=30, socket="" if default else str(listening)
        )
        self._ends = ends
        self._launches = SessionLaunches()
        return self

    @property
    def launches(self) -> SessionLaunches:
        """Match daemon replies to the helper's independently received events."""
        return self._launches

    def client(self) -> LuxClient:
        return MaintenanceClient.connect(self._identity, self._ends)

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
