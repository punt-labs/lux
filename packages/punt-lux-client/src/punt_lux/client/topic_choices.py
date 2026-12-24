"""Keep local app subscriptions across restarts, separate from socket state."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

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

    @classmethod
    def read(cls, db: sqlite3.Connection) -> Self:
        """Read both sets within the same transaction."""
        return cls(
            frozenset(row[0] for row in db.execute("SELECT name FROM topics")),
            frozenset(row[0] for row in db.execute("SELECT name FROM withdrawn")),
        )

    def edited(self, add: tuple[str, ...], remove: tuple[str, ...]) -> _Selection:
        return _Selection(
            self.desired.union(add).difference(remove),
            self.withdrawn.difference(add).union(remove),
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
        if not self._path.exists() and not self._path.is_symlink():
            return _Selection()
        try:
            return self.change((), ())
        except sqlite3.Error as exc:
            logger.error(
                "Cannot read Lux subscription preferences (%s)", type(exc).__name__
            )
            raise OSError("Cannot read Lux subscription preferences") from exc

    def change(self, add: tuple[str, ...], remove: tuple[str, ...]) -> _Selection:
        """Apply one atomic edit under the private Lux root."""
        if self._path.is_symlink():
            raise PermissionError("Refusing a linked Lux subscription database")
        with closing(sqlite3.connect(self._path, timeout=0.1)) as db, db:
            db.execute("BEGIN IMMEDIATE" if add or remove else "BEGIN")
            db.execute("CREATE TABLE IF NOT EXISTS topics (name TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS withdrawn (name TEXT PRIMARY KEY)")
            self._edit(db, add, remove)
            return _Selection.read(db)

    @staticmethod
    def _edit(
        db: sqlite3.Connection, add: tuple[str, ...], remove: tuple[str, ...]
    ) -> None:
        for topic in add:
            db.execute("DELETE FROM withdrawn WHERE name=?", (topic,))
            db.execute("INSERT OR IGNORE INTO topics VALUES (?)", (topic,))
        for topic in remove:
            db.execute("DELETE FROM topics WHERE name=?", (topic,))
            db.execute("INSERT OR IGNORE INTO withdrawn VALUES (?)", (topic,))


@final
class TopicChoices:
    """Distinguish desired topics from the last set sent on this socket."""

    _store: AppTopics | None
    _selection: _Selection
    _sent: _Selection
    _changed: asyncio.Event
    __slots__ = ("_changed", "_selection", "_sent", "_store")

    def __new__(cls, identity: ClientIdentity, *, local: bool) -> Self:
        self = super().__new__(cls)
        self._store = AppTopics(identity) if local and identity.kind == "app" else None
        self._selection = self._store.load() if self._store else _Selection()
        self._sent = _Selection()
        self._changed = asyncio.Event()
        return self

    @property
    def desired(self) -> frozenset[str]:
        """Return the latest requested set, even while disconnected."""
        return self._selection.desired

    def accepts(self, topic: str) -> bool:
        """Honor explicit withdrawals without discarding shared subscriptions."""
        return topic not in self._selection.withdrawn

    def change(
        self, *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()
    ) -> None:
        """Save first, then wake the listener to send the new selection."""
        selection = (
            self._store.change(add, remove)
            if self._store
            else self._selection.edited(add, remove)
        )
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
