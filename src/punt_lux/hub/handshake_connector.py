"""HandshakeConnector -- the ``AF_UNIX`` dialer and the shared handshake.

Extracted from :class:`DisplayLink.connect` (PY-OO-5, PY-IC-6): the
socket-open, send-timeout, and ``ReadyMessage``/``ConnectMessage`` handshake
sequence touches none of ``DisplayLink``'s listener-thread or reply-queue
state -- it needs only an endpoint, a spawn policy, a timeout budget, and this
connection's own declared identity (``kind`` plus :class:`HubId`) to build the
``ConnectMessage`` it sends. It satisfies the :class:`DisplayDialer` protocol
for the local leg, and its :meth:`complete_handshake` -- the transport-agnostic
tail (recv ``ReadyMessage``, send ``ConnectMessage``) -- is what the cross-host
:class:`~punt_lux.hub.cross_host_connector.CrossHostConnector` reuses on
a socket it opened over TLS, so the connect sequence is written once.
"""

from __future__ import annotations

import logging
import socket
from pathlib import Path
from typing import Literal, Self, final

from punt_lux.hub.handshake_outcome import (
    DisplayNotConnectedError,
    HandshakeResult,
)
from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.roster_handoff import RosterSession
from punt_lux.hub.ready_handshake import ReadyHandshake
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.kernel.send_timeout import set_send_timeout
from punt_lux.kernel.tls_residue import TLS_CALL
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model import ConnectMessage, send_message
from punt_lux.wire.model.hub_id import HubId

__all__ = ["HandshakeConnector", "HandshakeResult"]

logger = logging.getLogger(__name__)


@final
class HandshakeConnector:
    """Dials the display over ``AF_UNIX`` and performs the connect handshake.

    Owns the display-facing ``name`` and ``kind``, plus the local endpoint
    (``socket_path``) and whether to spawn the display when it is not already
    running.
    """

    _name: str | None
    _kind: Literal["hub", "test", "terminal"]
    _socket_path: Path | None
    _auto_spawn: bool

    def __new__(
        cls,
        *,
        name: str | None,
        kind: Literal["hub", "test", "terminal"],
        socket_path: str | Path | None = None,
        auto_spawn: bool = True,
    ) -> Self:
        self = super().__new__(cls)
        self._name = name
        self._kind = kind
        self._socket_path = Path(socket_path) if socket_path else None
        self._auto_spawn = auto_spawn
        return self

    @property
    def _hub_token(self) -> str:
        """The wire identity; a Hub's costs a name lookup the first time."""
        return (HubId.current() if self._kind != "test" else HubId.stub()).wire_token

    def resolve_identity(self) -> None:
        """Work out the declared identity now; a dialer calls this before connecting.

        It takes a name lookup that can last seconds, and the Display is waiting
        for ``ConnectMessage`` from the moment it sends ``ReadyMessage``.
        """
        if self._name:
            _ = self._hub_token

    def dial(self, connect_timeout: float) -> HandshakeResult:
        """Open the display socket and perform the Ready/Connect handshake.

        Raises:
            DisplayNotConnectedError: If the socket cannot connect, no compatible Ready
                message arrives, or the identity cannot be sent.
            RuntimeError: If starting the local display times out.
            ValueError: If the Ready frame is malformed.
        """
        dp = DisplayPaths(self._socket_path)
        path = dp.ensure(connect_timeout) if self._auto_spawn else dp.socket_path
        self._socket_path = path  # cache the resolved default for a later re-dial

        self.resolve_identity()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect(str(path))
        except (ConnectionRefusedError, FileNotFoundError, OSError) as exc:
            sock.close()
            msg = f"Cannot connect to display at {path}: {exc}"
            raise DisplayNotConnectedError(msg) from exc

        set_send_timeout(sock)
        return self.complete_handshake(sock, str(path), connect_timeout)

    def complete_handshake(
        self, sock: socket.socket, endpoint: str, connect_timeout: float
    ) -> HandshakeResult:
        """Receive Ready and send Connect on an open socket.

        The handshake closes the socket on failure.

        Raises:
            DisplayNotConnectedError: If no compatible Ready message arrives or the
                identity cannot be sent.
            ValueError: If the Ready frame is malformed.
        """
        ready = ReadyHandshake.receive(sock, endpoint, connect_timeout)
        try:
            mesh = self._send_identity(sock) if self._name else None
        except (OSError, ValueError) as exc:
            sock.close()
            err = f"ConnectMessage failed after handshake: {exc}"
            raise DisplayNotConnectedError(err) from exc
        logger.info("Connected to display at %s (protocol %s)", endpoint, ready.version)
        return HandshakeResult(
            sock=sock,
            endpoint=endpoint,
            ready=ready,
            sent_connect=bool(self._name),
            mesh=mesh,
        )

    def _send_identity(self, sock: socket.socket) -> RosterSession | None:
        """Send the identity and retain only an explicitly advertised mesh session."""
        instance_id = ""
        mesh = None
        if self._kind == "hub":
            directory = HubPaths().dir
            instance_id = HubInstance(directory).instance_id()
            if instance_id:
                mesh = RosterSession.open(
                    sock, directory, instance_id, HubId.current().hostname
                )
        connect = self._connect_message(instance_id, mesh)
        with TLS_CALL:
            send_message(sock, connect, seq=1)
        return mesh

    def _connect_message(
        self, instance_id: str, mesh: RosterSession | None
    ) -> ConnectMessage:
        """Build the declaration only after a compatible greeting."""
        return ConnectMessage(
            name=self._name or "",
            kind=self._kind,
            hub_id=self._hub_token,
            hub_instance_id=instance_id,
            mesh=mesh.declaration if mesh else None,
        )
