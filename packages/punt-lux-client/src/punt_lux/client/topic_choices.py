"""Keep local app subscriptions across restarts, separate from socket state."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ClassVar, Self, final
from weakref import WeakValueDictionary

from punt_lux.client.retry_delay import RetryDelay
from punt_lux.client.topic_edits import TopicEdits
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.messages.listen import SubscribeFrame

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.client.end_leg import Sender
    from punt_lux.wire.model.client_identity import ClientIdentity

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Selection:
    """An unmentioned topic can belong to another caller sharing the writer."""

    desired: frozenset[str] = frozenset()
    withdrawn: frozenset[str] = frozenset()
    revision: int = field(default=0, compare=False)

    @classmethod
    def read(cls, db: sqlite3.Connection, revision: int) -> Self:
        """Read both sets within the same transaction."""
        return cls(
            frozenset(row[0] for row in db.execute("SELECT name FROM topics")),
            frozenset(row[0] for row in db.execute("SELECT name FROM withdrawn")),
            revision,
        )

    def edited(self, add: tuple[str, ...], remove: tuple[str, ...]) -> _Selection:
        return _Selection(
            self.desired.union(add).difference(remove),
            self.withdrawn.difference(add).union(remove),
            self.revision,
        )

    def changes_since(self, sent: _Selection) -> SubscribeFrame:
        return SubscribeFrame(
            topics=tuple(sorted(self.desired - sent.desired)),
            remove=tuple(sorted(self.withdrawn - sent.withdrawn)),
        )


@final
class AppTopics:
    """Commit only requested topic changes, even when another client also edits."""

    _path: Path
    __slots__ = ("_path",)

    def __new__(cls, identity: ClientIdentity) -> Self:
        self = super().__new__(cls)
        root = LuxHome.resolve().prepare_root()
        self._path = root / f"topics-{identity.connection_id}.sqlite3"
        return self

    def load(self) -> _Selection:
        """Read the committed choices, treating only a missing file as empty."""
        return self.current(TopicEdits())

    def current(self, pending: TopicEdits) -> _Selection:
        """Reconcile pending changes against a consistent committed snapshot."""
        if not self._path.exists() and not self._path.is_symlink():
            return _Selection()
        try:
            return self._transaction(pending, write=False)
        except sqlite3.Error as exc:
            logger.error(
                "Cannot read Lux subscription preferences (%s)", type(exc).__name__
            )
            raise OSError("Cannot read Lux subscription preferences") from exc

    def change(self, add: tuple[str, ...], remove: tuple[str, ...]) -> _Selection:
        """Apply an edit through the same retry queue as a running listener."""
        self._require_unlinked()
        return _TopicSaves.shared(self).change(add, remove)

    @property
    def path(self) -> Path:
        """Identify the app's private store for sharing pending choices."""
        return self._path

    def save(self, edits: TopicEdits) -> _Selection:
        """Check for superseding edits and save under the same write lock."""
        return self._transaction(edits, write=True)

    def _transaction(self, edits: TopicEdits, *, write: bool) -> _Selection:
        with closing(self._connect(write=write)) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            db.execute("CREATE TABLE IF NOT EXISTS topics (name TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS withdrawn (name TEXT PRIMARY KEY)")
            revision = TopicEdits.revision(db)
            edits.reconcile(db)
            if write and edits:
                revision += 1
                edits.apply(db, revision)
            return _Selection.read(db, revision)

    def _require_unlinked(self) -> None:
        if self._path.is_symlink():
            raise PermissionError("Refusing a linked Lux subscription database")

    def _connect(self, *, write: bool) -> sqlite3.Connection:
        self._require_unlinked()
        # Writers have their own retry loop. Allow readers a brief commit window.
        return sqlite3.connect(self._path, timeout=0 if write else 0.1)


@final
class _TopicSaves:
    """Share unsaved edits across local listeners, even before listen starts."""

    _stores: ClassVar[WeakValueDictionary[Path, _TopicSaves]] = WeakValueDictionary()
    _registry_lock: ClassVar[threading.Lock] = threading.Lock()
    _store: AppTopics
    _pending: TopicEdits
    _lock: threading.Lock
    _selection: _Selection
    _retrying: bool
    _settled: threading.Event

    def __new__(cls, store: AppTopics) -> Self:
        self = super().__new__(cls)
        self._store = store
        self._pending = TopicEdits()
        self._lock = threading.Lock()
        self._selection = _Selection()
        self._retrying = False
        self._settled = threading.Event()
        return self

    @classmethod
    def shared(cls, store: AppTopics) -> _TopicSaves:
        """Keep only live listeners and outstanding saves in the registry."""
        with cls._registry_lock:
            return cls._stores.setdefault(store.path, cls(store))

    def load(self) -> _Selection:
        """Read other clients' commits, preserving local unsaved intent."""
        with self._lock:
            try:
                saved = self._store.current(self._pending)
            except OSError:
                if not self._pending:
                    raise
                return self._selection
            self._selection = self._overlay(saved)
            if not self._pending:
                self._settled.set()
            return self._selection

    def _overlay(self, saved: _Selection) -> _Selection:
        return saved.edited(
            self._pending.topics(enabled=True), self._pending.topics(enabled=False)
        )

    def change(self, add: tuple[str, ...], remove: tuple[str, ...]) -> _Selection:
        """Apply immediately and start one independent retry loop on failure."""
        with self._lock:
            try:
                self._selection = self._overlay(self._store.current(self._pending))
            except OSError:
                logger.warning(
                    "Using last known subscription revision until storage recovers"
                )
            self._selection = self._selection.edited(add, remove)
            self._pending.record(add, remove, self._selection.revision)
            self._settled.clear()
            if not self._save() and not self._retrying:
                self._retrying = True
                threading.Thread(
                    target=self._retry, daemon=True, name="lux-topics"
                ).start()
            return self._selection

    def _save(self) -> bool:
        """Commit only the current batch under the editor lock."""
        try:
            self._selection = self._store.save(self._pending)
        except (sqlite3.Error, OSError) as error:
            logger.warning(
                "Cannot save Lux subscriptions (%s); retrying. A restart may "
                "restore earlier choices until the save succeeds.",
                type(error).__name__,
            )
            return False
        self._pending = TopicEdits()
        self._settled.set()
        return True

    def _retry(self) -> None:
        """Back off indefinitely, checking for newer choices before each attempt."""
        delay = RetryDelay(0.1, 5.0)
        while True:
            self._settled.wait(delay.advance())
            with self._lock:
                if not self._pending or self._save():
                    self._retrying = False
                    logger.info("Lux subscription preferences saved")
                    return


@final
class TopicChoices:
    """Distinguish desired topics from the last set sent on this socket."""

    _store: _TopicSaves | None
    _selection: _Selection
    _sent: _Selection
    _changed: asyncio.Event
    __slots__ = ("_changed", "_selection", "_sent", "_store")

    def __new__(cls, identity: ClientIdentity, *, local: bool) -> Self:
        self = super().__new__(cls)
        self._store = (
            _TopicSaves.shared(AppTopics(identity))
            if local and identity.kind == "app"
            else None
        )
        self._selection = self._store.load() if self._store else _Selection()
        self._sent = _Selection()
        self._changed = asyncio.Event()
        return self

    @property
    def desired(self) -> frozenset[str]:
        """Return the latest requested set, even while disconnected."""
        self._refresh()
        return self._selection.desired

    def accepts(self, topic: str) -> bool:
        """Honor explicit withdrawals without discarding shared subscriptions."""
        try:
            self._refresh()
        except OSError:
            logger.warning("Cannot confirm Lux subscription; withholding event")
            return False
        return topic not in self._selection.withdrawn

    def _refresh(self) -> None:
        if self._store:
            self._update(self._store.load())

    def change(
        self, *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()
    ) -> None:
        """Wake the listener even if a choice still needs to be saved."""
        selection = (
            self._store.change(add, remove)
            if self._store
            else self._selection.edited(add, remove)
        )
        self._update(selection)

    def _update(self, selection: _Selection) -> None:
        if selection != self._selection:
            self._selection = selection
            self._changed.set()

    async def renewal_due(self, interval: float) -> bool:
        """Wake at a topic change or the next lease renewal."""
        try:
            async with asyncio.timeout(interval):
                await self._changed.wait()
        except TimeoutError:
            return True
        return False

    async def sync(self, connection: Sender, *, fresh: bool = False) -> None:
        """Send a delta on a live socket or the full selection after a handshake."""
        self._changed.clear()
        if self._store:
            self._selection = self._store.load()
        sent = _Selection() if fresh else self._sent
        selection = self._selection
        if selection != sent:
            frame = selection.changes_since(sent)
            await connection.send(frame.model_dump_json())
        self._sent = selection
