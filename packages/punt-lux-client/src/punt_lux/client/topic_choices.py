"""Keep local app subscriptions across restarts, separate from socket state."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.messages.listen import SubscribeFrame

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.client.end_leg import Sender
    from punt_lux.wire.model.client_identity import ClientIdentity

logger = logging.getLogger(__name__)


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

    def load(self) -> frozenset[str]:
        """Read the committed choices, treating only a missing file as empty."""
        if not self._path.exists() and not self._path.is_symlink():
            return frozenset()
        try:
            return self.change((), ())
        except sqlite3.Error as exc:
            logger.error(
                "Cannot read Lux subscription preferences (%s)", type(exc).__name__
            )
            raise OSError("Cannot read Lux subscription preferences") from exc

    def change(self, add: tuple[str, ...], remove: tuple[str, ...]) -> frozenset[str]:
        """Apply one atomic edit under the private Lux root."""
        if self._path.is_symlink():
            raise PermissionError("Refusing a linked Lux subscription database")
        with closing(sqlite3.connect(self._path, timeout=0.1)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS topics (name TEXT PRIMARY KEY)")
            db.executemany(
                "INSERT OR IGNORE INTO topics VALUES (?)", ((t,) for t in add)
            )
            db.executemany("DELETE FROM topics WHERE name=?", ((t,) for t in remove))
            return frozenset(row[0] for row in db.execute("SELECT name FROM topics"))


@final
class TopicChoices:
    """Distinguish desired topics from the last set sent on this socket."""

    _store: AppTopics | None
    _desired: frozenset[str]
    _sent: frozenset[str]
    _changed: asyncio.Event
    __slots__ = ("_changed", "_desired", "_sent", "_store")

    def __new__(cls, identity: ClientIdentity, *, local: bool) -> Self:
        self = super().__new__(cls)
        self._store = AppTopics(identity) if local and identity.kind == "app" else None
        self._desired = self._store.load() if self._store else frozenset()
        self._sent = frozenset()
        self._changed = asyncio.Event()
        return self

    @property
    def desired(self) -> frozenset[str]:
        """Return the latest requested set, even while disconnected."""
        return self._desired

    def change(
        self, *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()
    ) -> None:
        """Save first, then wake the listener to send the new selection."""
        desired = (
            self._store.change(add, remove)
            if self._store
            else self._desired.union(add).difference(remove)
        )
        if desired != self._desired:
            self._desired = desired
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
            self._desired = self._store.load()
        sent = frozenset[str]() if fresh else self._sent
        desired = self._desired
        if desired != sent:
            frame = SubscribeFrame(
                topics=tuple(sorted(desired - sent)),
                remove=tuple(sorted(sent - desired)),
            )
            await connection.send(frame.model_dump_json())
        self._sent = desired
