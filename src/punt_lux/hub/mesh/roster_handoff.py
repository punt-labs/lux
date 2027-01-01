"""Bind introductions to one authenticated Display and one explicit choice."""

from __future__ import annotations

import hashlib
import logging
import ssl
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from threading import Event, Lock
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.link.runtime import PendingRoster
from punt_lux.hub.mesh.roster_cache import RosterCache
from punt_lux.hub.mesh.roster_intent import RosterIntent

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable
    from pathlib import Path

    from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
    from punt_lux.wire.model.messages.connect_message import MeshDeclaration

__all__ = ["RosterHandoff", "RosterSession"]
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Snapshot:
    """Interrupt a retry when its dial or introduction is superseded."""

    choice: MeshDeclaration
    roster: MeshRoster
    cancelled: Event = field(default_factory=Event)
    _last_absent: tuple[tuple[MeshPeer, int], ...] = ()

    def supersedes(self, old: _Snapshot) -> bool:
        if self.choice != old.choice:
            return self.choice.generation > old.choice.generation
        return self.roster.revision > old.roster.revision or (
            self.roster == old.roster and old.cancelled.is_set()
        )

    def following(self, old: _Snapshot) -> Self:
        """Carry removals through retries and re-additions, bounded by roster size."""
        if self.choice != old.choice:
            return self
        previous = dict(old._last_absent)
        members = set(old.roster.peers)
        absent = tuple(
            (p, previous.get(p, -1) if p in members else old.roster.revision)
            for p in self.roster.peers
        )
        return replace(self, _last_absent=absent)

    def _continuous(self, saved: MeshRoster) -> bool:
        """Require durable membership newer than every intervening removal."""
        return set(self.roster.peers).issubset(saved.peers) and all(
            revision < saved.revision for _, revision in self._last_absent
        )

    def _superseded(self, saved: MeshRoster) -> bool:
        if self.roster.revision != saved.revision:
            return self.roster.revision < saved.revision
        if self.roster != saved:
            raise ValueError("conflicting Room introduction at saved revision")
        return True

    def restrict(self, saved: MeshRoster | None) -> MeshRoster | PendingRoster | None:
        """Expose only persisted endpoints while applying removals immediately."""
        if saved is not None and self._superseded(saved):
            return saved
        latest = self.roster.peers
        if self.choice.peer not in latest:
            return None
        if saved is not None and self._continuous(saved):
            return self.roster
        return PendingRoster(
            tuple(p.instance_id for p in latest if p != self.choice.peer)
        )


@final
class _Introductions:
    """Share a removal across the Display reader and the separate runtime."""

    _lock = Lock()
    _latest: ClassVar[dict[tuple[Path, str], _Snapshot]] = {}
    _listeners: ClassVar[dict[tuple[Path, str], Callable[[], None]]] = {}
    _key: tuple[Path, str]
    __slots__ = ("_key",)

    def __new__(cls, directory: Path, authority: str) -> Self:
        self = super().__new__(cls)
        self._key = directory, authority
        return self

    def listen(self, notify: Callable[[], None] | None) -> None:
        with self._lock:
            if notify is None:
                self._listeners.pop(self._key, None)
            else:
                self._listeners[self._key] = notify

    def changed(self, choice: MeshDeclaration) -> None:
        with self._lock:
            old = self._latest.get(self._key)
            if old and old.choice.generation < choice.generation:
                old.cancelled.set()
                del self._latest[self._key]

    def offer(self, item: _Snapshot) -> bool:
        with self._lock:
            old = self._latest.get(self._key)
            if old:
                if not item.supersedes(old):
                    return False
                item = item.following(old)
                old.cancelled.set()
            self._latest[self._key] = item
            if notify := self._listeners.get(self._key):
                notify()
            return True

    def restrict(
        self, choice: MeshDeclaration, saved: MeshRoster | None
    ) -> MeshRoster | PendingRoster | None:
        """Remove immediately; never grant new access based on an unsaved write."""
        with self._lock:
            item = self._latest.get(self._key)
            if not item or item.choice != choice:
                return saved
            return item.restrict(saved)


@final
class RosterHandoff:
    """Make only consented, current introductions available to the link owner."""

    _intent: RosterIntent
    _cache: RosterCache
    _instance: HubInstance
    _introductions: _Introductions
    __slots__ = ("_cache", "_instance", "_intent", "_introductions")

    def __new__(cls, directory: Path, authority: str) -> Self:
        self = super().__new__(cls)
        self._intent = RosterIntent(directory, authority)
        self._instance = HubInstance(directory)
        self._cache = RosterCache(directory, authority)
        self._introductions = _Introductions(directory, authority)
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
        self._introductions.changed(choice)

    def offer(self, item: _Snapshot) -> bool:
        """Make withdrawals effective before starting any disk work."""
        return self._introductions.offer(item)

    def listen(self, notify: Callable[[], None] | None) -> None:
        """Wake the Room loop for introductions received on the scene thread."""
        self._introductions.listen(notify)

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
            roster = self.read_roster(layout_id)
            return None if isinstance(roster, PendingRoster) else roster
        except (OSError, ValueError):
            logger.warning("Room discovery unavailable; check private mesh state")
            return None

    def read_roster(self, layout_id: str) -> MeshRoster | PendingRoster | None:
        """Let the runtime distinguish a failed read from a withdrawn roster."""
        choice = self._intent.read()
        if not choice or choice.action != "join" or choice.layout_id != layout_id:
            return None
        saved = self._cache.load(layout_id, consent=choice.generation)
        roster = self._introductions.restrict(choice, saved)
        if roster is None or (
            not isinstance(roster, PendingRoster) and choice.peer not in roster.peers
        ):
            return None
        if not self._authorized(choice):
            raise OSError("Cannot verify Room consent and Hub identity")
        return roster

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
            active=lambda: self._authorized(choice) and active(),
        )


@final
class RosterSession:
    """A bounded, ordered handoff from a verified Hub scene dial to disk."""

    _owner: RosterHandoff
    _choice: MeshDeclaration
    _pool: ThreadPoolExecutor
    _lock: Lock
    _closed: Event
    _pending: tuple[_Snapshot, Callable[[], bool]] | None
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
        if self._choice.action != "join" or roster.layout_id != self._choice.layout_id:
            return
        with self._lock:
            if self._closed.is_set() or not active():
                return
            item = _Snapshot(self._choice, roster)
            if not self._owner.offer(item):
                return
            self._pending = item, active
            if not self._writing:
                self._writing = True
                self._pool.submit(self._drain)

    def _drain(self) -> None:
        while True:
            with self._lock:
                snapshot = self._pending
                if snapshot is None:
                    self._writing = False
                    return
            self._write(*snapshot)
            snapshot[0].cancelled.set()
            with self._lock:
                if self._pending is snapshot:
                    self._pending = None

    def _write(self, item: _Snapshot, active: Callable[[], bool]) -> None:
        def current() -> bool:
            # Retirement can race the dial's own activity check.
            return active() and not item.cancelled.is_set()

        delay = 1
        while current():
            try:
                self._owner.accept(self._choice, item.roster, current)
                return
            except ValueError:
                logger.warning("Rejected Room roster; check revision and local state")
                return
            except OSError:
                logger.warning(
                    "Room roster unsaved; restart may restore old peers. "
                    "Check storage; retrying in %s seconds",
                    delay,
                )
                item.cancelled.wait(delay)
                delay = min(30, delay * 2)

    def close(self) -> None:
        """Retire this dial without waiting for a blocked cache write."""
        with self._lock:
            self._closed.set()
            if self._pending:
                self._pending[0].cancelled.set()
            self._pending = None
        self._pool.shutdown(wait=False, cancel_futures=True)
