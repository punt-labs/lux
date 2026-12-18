"""Unix socket server for non-blocking client multiplexing."""

from __future__ import annotations

import contextlib
import errno
import logging
import select
import socket
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self

from punt_lux.display.client_reader import ClientReader
from punt_lux.display.client_registry import ClientRegistry
from punt_lux.display.client_sender import ClientSender
from punt_lux.display.nonblocking import Nonblocking
from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model import ReadyMessage

if TYPE_CHECKING:
    from punt_lux.wire.model.identity import HubId

__all__ = ["SocketListener", "SocketListenerCallbacks"]

logger = logging.getLogger(__name__)

# EADDRINUSE (Linux) / EEXIST (macOS/BSD): a concurrent binder won the race.
_BIND_RACE_ERRNOS = frozenset({errno.EADDRINUSE, errno.EEXIST})

# Large backlog so a briefly-stalled display (hung render loop, GPU stall)
# isn't misread as dead -- far beyond lux's real client count.
_LISTEN_BACKLOG = 128


class SocketListener:
    """Accept/poll/read/send/remove clients; reactions delegate to callbacks."""

    _server_sock: socket.socket | None
    _clients: list[socket.socket]
    _registry: ClientRegistry
    _callbacks: SocketListenerCallbacks
    _sender: ClientSender
    _reader: ClientReader

    def __new__(cls, callbacks: SocketListenerCallbacks) -> Self:
        self = super().__new__(cls)
        self._server_sock = None
        self._clients = []
        self._registry = ClientRegistry()
        self._callbacks = callbacks
        self._sender = ClientSender(self)
        self._reader = ClientReader(
            registry=self._registry,
            callbacks=callbacks,
            host=self,
            sender=self._sender,
        )
        return self

    @classmethod
    def with_sender(
        cls, callbacks: SocketListenerCallbacks
    ) -> tuple[Self, ClientSender]:
        """Make a listener and the one sender that writes to its clients.

        The sender is handed to the objects that send, once, at construction: the
        listener keeps no accessor, so nothing reaches through it to write.
        """
        listener = cls(callbacks)
        return listener, listener._sender

    def is_client(self, sock: socket.socket) -> bool:
        """Return whether ``sock`` is still a live registered client (ClientHost)."""
        return sock in self._clients

    # -- public properties --------------------------------------------------

    @property
    def server_sock(self) -> socket.socket | None:
        """Return the listening socket, or ``None`` before setup."""
        return self._server_sock

    @property
    def clients(self) -> list[socket.socket]:
        """Return the list of connected client sockets."""
        return self._clients

    @property
    def client_names(self) -> dict[int, str]:
        """Return fd-to-display-name mapping."""
        return self._registry.client_names

    @property
    def client_connect_times(self) -> dict[int, float]:
        """Return fd-to-connect-timestamp mapping."""
        return self._registry.client_connect_times

    def client_report(self, **_kwargs: object) -> dict[str, object]:
        """Return connected clients in the format used by the list-clients query."""
        return self._registry.report()

    @property
    def fd_to_client(self) -> dict[int, socket.socket]:
        """Return fd-to-socket mapping for O(1) lookup."""
        return self._registry.fd_to_client

    @property
    def client_count(self) -> int:
        """Return how many clients are currently connected."""
        return len(self._clients)

    # -- lifecycle ----------------------------------------------------------

    def setup(self, socket_path: Path) -> bool:
        """Bind and listen; return ``False`` if a live display already owns it.

        Self-arbitrating under ``DisplayPaths.bind_lock``, so concurrent binders
        never unlink or bind over a live owner. A lost bind race
        (``EADDRINUSE``/``EEXIST``) returns ``False``; any other ``OSError`` fails loud.
        """
        dp = DisplayPaths(socket_path)
        with dp.bind_lock():
            if dp.is_running():
                logger.info("display already running at %s; exiting", socket_path)
                return False
            dp.cleanup_stale()  # unlinks only a confirmed-dead socket, under the lock
            socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            socket_path.parent.chmod(0o700)
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.bind(str(socket_path))
                sock.listen(_LISTEN_BACKLOG)
                Nonblocking.set(sock)
            except OSError as exc:
                sock.close()  # close on every failure path — never leak the bound fd
                if exc.errno not in _BIND_RACE_ERRNOS:
                    raise  # real failure (permissions, bad path, listen) fails loud
                logger.info("lost bind race at %s; exiting", socket_path)
                return False
            self._server_sock = sock
            return True

    def shutdown(self) -> None:
        """Close all client connections and the server socket."""
        for client in self._clients:
            with contextlib.suppress(OSError):
                client.close()
        self._clients.clear()
        self._registry.clear()
        self._reader.clear()
        if self._server_sock is not None:
            self._server_sock.close()
            self._server_sock = None

    # -- per-frame operations -----------------------------------------------

    def accept_connections(self) -> None:
        """Accept any pending AF_UNIX client connections (non-blocking)."""
        if self._server_sock is None:
            return
        readable, _, _ = select.select([self._server_sock], [], [], 0)
        if not readable:
            return
        try:
            conn, _ = self._server_sock.accept()
        except (BlockingIOError, OSError):
            return
        Nonblocking.set(conn)
        self._admit(conn)

    def promote_connection(self, conn: socket.socket) -> None:
        """Admit a cross-host peer whose mTLS handshake has already completed.

        The single door a TLS-verified :class:`ssl.SSLSocket` enters the
        ordinary client set through, after ``CrossHostListener`` hands it back
        from :meth:`~punt_lux.display.cross_host_listener.CrossHostListener.pump_ready`.
        It registers exactly as :meth:`accept_connections` does an ``AF_UNIX``
        peer -- connection recorded, ``ReadyMessage`` sent -- and, critically,
        records **no identity**: the promoted fd is ``kind_of() is None`` until
        its own ``ConnectMessage`` arrives, so the content gate turns away any
        ``SceneMessage`` it sends before Gate 2 (system.tex §"Coexistence with
        the Local Fast Path", Invariant 1), uniformly with the local path.
        """
        Nonblocking.set(conn)
        self._admit(conn)

    def _admit(self, conn: socket.socket) -> None:
        """Record a freshly-connected, non-blocking socket and greet it.

        The one registration path both legs converge on: append to the client
        set, open a reader, and send the ``ReadyMessage`` first frame. No
        identity is recorded here -- that waits for the peer's own
        ``ConnectMessage`` -- so a not-yet-identified fd cannot bear content.
        """
        fd = conn.fileno()
        self._clients.append(conn)
        self._registry.register_connection(fd, conn)
        logger.debug("Client connected (total: %d)", self.client_count)
        self._sender.reply_to_client(conn, ReadyMessage())

    def poll_clients(self) -> None:
        """Read + dispatch from readable clients, plus any ``recv()``-wants-write fd."""
        if not self._clients:
            return
        watch_write = self._reader.writable_sockets(self._registry.fd_to_client)
        readable, writable, errored = select.select(
            self._clients, watch_write, self._clients, 0
        )
        for sock in errored:
            self.remove_client(sock)
        for sock in {*readable, *writable} & set(self._clients):
            self._reader.read(sock)

    # -- client management --------------------------------------------------

    def remove_client(self, sock: socket.socket) -> None:
        """Remove a client socket and clean up per-client state."""
        if sock not in self._clients:
            return  # already removed -- make idempotent
        self._clients.remove(sock)
        fd = self._registry.fd_of(sock)
        if fd is None or fd < 0:  # never registered, or under the closed-socket -1
            fd = self._live_fd(sock)  # only a live fd names it
        if fd is not None:
            self._registry.forget_connection(fd)
            self._reader.forget(fd)
            self._callbacks.on_client_disconnected(fd)  # domain-specific cleanup
            # Popped last: a departure reaction (FrameBook/MenuReplica
            # cleanup) still resolves this fd's HubId via hub_id_of() here.
            self._registry.forget_hub_id(fd)
        with contextlib.suppress(OSError):
            sock.close()
        logger.debug("Client disconnected (remaining: %d)", self.client_count)

    @staticmethod
    def _live_fd(sock: socket.socket) -> int | None:
        """Return sock's fd if live, else None (a closed sock's is -1, not a raise)."""
        try:
            fd = sock.fileno()
        except OSError:
            fd = -1
        return fd if fd >= 0 else None

    def register_client_identity(
        self,
        fd: int,
        *,
        kind: Literal["hub", "test"],
        name: str,
        connect_time: float,
        hub_id: HubId | None = None,
    ) -> None:
        """Record a client's declared kind, name, ``HubId``, and connect time.

        ``hub_id`` omitted stands in for a same-host caller with no real Hub in
        play (a test probe); :meth:`ClientRegistry.identify` substitutes the
        stub identity. Production callers (``hub_reconciliation``) always pass
        the sender's real, verified ``HubId``.
        """
        self._registry.identify(
            fd, kind=kind, name=name, hub_id=hub_id, connect_time=connect_time
        )

    def kind_of(self, fd: int) -> Literal["hub", "test"] | None:
        """Return the declared kind for ``fd``, or ``None`` before it identifies."""
        return self._registry.kind_of(fd)

    def hub_id_of(self, fd: int) -> HubId | None:
        """Return the declared ``HubId`` for ``fd``, or ``None`` if unidentified."""
        return self._registry.hub_id_of(fd)

    def peer_hub_id_of(self, fd: int) -> HubId | None:
        """Return ``fd``'s ``HubId`` if it is a Hub, ``None`` for a probe or unknown."""
        return self._registry.peer_hub_id_of(fd)

    def hub_fd_for(self, hub_id: HubId) -> int | None:
        """Return the live fd currently declaring ``kind="hub"`` with this ``HubId``."""
        return self._registry.hub_fd_for(hub_id)

    def fd_for_hub_token(self, token: str) -> int | None:
        """Return the live fd declaring this ``HubId.wire_token`` -- a menu's Hub."""
        return self._registry.fd_for_hub_token(token)
