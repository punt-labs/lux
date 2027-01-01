"""Bind introductions to one authenticated Display and one explicit choice."""

from __future__ import annotations

import hashlib
import logging
import ssl
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.roster_cache import RosterCache
from punt_lux.hub.mesh.roster_intent import RosterIntent

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable
    from pathlib import Path

    from punt_lux.wire.mesh.roster import MeshRoster
    from punt_lux.wire.model.messages.connect_message import MeshDeclaration

__all__ = ["RosterHandoff", "RosterSession"]
logger = logging.getLogger(__name__)


@final
class RosterHandoff:
    """Make only consented, current introductions available to the link owner."""

    _intent: RosterIntent
    _cache: RosterCache
    _instance: HubInstance
    __slots__ = ("_cache", "_instance", "_intent")

    def __new__(cls, directory: Path, authority: str) -> Self:
        self = super().__new__(cls)
        self._intent = RosterIntent(directory, authority)
        self._instance = HubInstance(directory)
        self._cache = RosterCache(directory, authority)
        return self

    @staticmethod
    def authority(context: ssl.SSLContext, hostname: str) -> str:
        """Identify the configured Display by verified name and pinned trust set."""
        if (
            not hostname
            or not context.check_hostname
            or context.verify_mode != ssl.CERT_REQUIRED
        ):
            raise ValueError("mesh discovery requires verified Display TLS")
        anchors = sorted(
            hashlib.sha256(cert).hexdigest()
            for cert in context.get_ca_certs(binary_form=True)
        )
        if not anchors:
            raise ValueError("missing Display trust anchor")
        return ":".join([hostname.lower(), *anchors])

    def configure(self, choice: MeshDeclaration) -> None:
        """Persist the link owner's explicit choice for the next handshake."""
        if self._instance.existing_id() != choice.peer.instance_id:
            raise ValueError("Room choice does not belong to this Hub store")
        self._intent.configure(choice)

    @property
    def choice(self) -> MeshDeclaration | None:
        """Return the effective local choice, including a pending withdrawal."""
        return self._intent.read()

    @property
    def warning(self) -> str:
        """Return any failure saving the current choice."""
        return self._intent.warning

    def declaration(self, instance_id: str, hostname: str) -> MeshDeclaration | None:
        """Advertise only the configured node, including a pending withdrawal."""
        choice = self._intent.read()
        if choice and (choice.peer.instance_id, choice.peer.hostname) == (
            instance_id,
            hostname,
        ):
            return choice
        return None

    def current(self, layout_id: str) -> MeshRoster | None:
        """Read the trusted offline list if this layout is still enabled."""
        try:
            choice = self._intent.read()
            if not choice or choice.action != "join" or choice.layout_id != layout_id:
                return None
            roster = self._cache.load(layout_id, consent=choice.generation)
            if roster and choice.peer in roster.peers and self._authorized(choice):
                return roster
        except (OSError, ValueError):
            logger.warning("Room discovery unavailable; check private mesh state")
        return None

    def _authorized(self, choice: MeshDeclaration) -> bool:
        return (
            self._instance.existing_id() == choice.peer.instance_id
            and self._intent.read() == choice
        )

    def accept(
        self, choice: MeshDeclaration, roster: MeshRoster, active: Callable[[], bool]
    ) -> None:
        """Recheck consent before committing a snapshot, including removals."""
        if choice.layout_id != roster.layout_id or choice.action != "join":
            raise ValueError("unsolicited Room roster")
        if not self._authorized(choice):
            return
        self._cache.save(
            roster,
            consent=choice.generation,
            active=lambda: active() and self._authorized(choice),
        )


@final
class RosterSession:
    """A bounded, ordered handoff from a verified Hub scene dial to disk."""

    _owner: RosterHandoff
    _choice: MeshDeclaration
    _pool: ThreadPoolExecutor
    _lock: Lock
    _closed: Event
    _pending: MeshRoster | None
    _writing: bool
    __slots__ = (
        "_choice",
        "_closed",
        "_lock",
        "_owner",
        "_pending",
        "_pool",
        "_writing",
    )

    def __new__(cls, owner: RosterHandoff, choice: MeshDeclaration) -> Self:
        self = super().__new__(cls)
        self._owner = owner
        self._choice = choice
        self._pool = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="lux-hub-roster"
        )
        self._lock = Lock()
        self._closed = Event()
        self._pending = None
        self._writing = False
        return self

    @classmethod
    def open(
        cls, sock: socket.socket, directory: Path, instance_id: str, hostname: str
    ) -> Self | None:
        """Bind the opt-in to the authenticated socket, never a Unix tunnel."""
        if not isinstance(sock, ssl.SSLSocket) or sock.version() != "TLSv1.3":
            return None
        try:
            authority = RosterHandoff.authority(
                sock.context, sock.server_hostname or ""
            )
            owner = RosterHandoff(directory, authority)
            choice = owner.declaration(instance_id, hostname)
            return cls(owner, choice) if choice else None
        except (OSError, ValueError):
            logger.warning(
                "Invalid Room consent or trust; continuing without discovery"
            )
            return None

    @property
    def declaration(self) -> MeshDeclaration:
        """Return this dial's immutable advertisement."""
        return self._choice

    def submit(self, roster: MeshRoster, active: Callable[[], bool]) -> None:
        """Queue a snapshot without doing disk I/O under the scene reader locks."""
        if roster.layout_id != self._choice.layout_id:
            return
        with self._lock:
            if self._closed.is_set():
                return
            if self._pending and self._pending.revision >= roster.revision:
                return
            self._pending = roster
            if not self._writing:
                self._writing = True
                self._pool.submit(self._drain, active)

    def _drain(self, active: Callable[[], bool]) -> None:
        while True:
            with self._lock:
                snapshot = self._pending
                self._pending = None
                if snapshot is None:
                    self._writing = False
                    return
            self._write(snapshot, active)

    def _write(self, roster: MeshRoster, active: Callable[[], bool]) -> None:
        try:
            if active():
                self._owner.accept(
                    self._choice, roster, lambda: active() and not self._closed.is_set()
                )
        except (OSError, ValueError):
            logger.warning(
                "Could not accept Room roster; check revision and local storage"
            )

    def close(self) -> None:
        """Retire this dial without waiting for a blocked cache write."""
        with self._lock:
            self._closed.set()
            self._pending = None
        self._pool.shutdown(wait=False, cancel_futures=True)
