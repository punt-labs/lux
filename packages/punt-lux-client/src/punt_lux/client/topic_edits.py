"""Version individual topic choices so a delayed retry cannot undo a newer edit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    import sqlite3


@dataclass(frozen=True, slots=True)
class _Edit:
    enabled: bool
    observed: int

    def apply(self, db: sqlite3.Connection, topic: str, revision: int) -> None:
        """Record this change and its revision in the same transaction."""
        db.execute(
            "INSERT OR REPLACE INTO topic_versions VALUES (?, ?)", (topic, revision)
        )
        if self.enabled:
            db.execute("DELETE FROM withdrawn WHERE name=?", (topic,))
            db.execute("INSERT OR IGNORE INTO topics VALUES (?)", (topic,))
        else:
            db.execute("DELETE FROM topics WHERE name=?", (topic,))
            db.execute("INSERT OR IGNORE INTO withdrawn VALUES (?)", (topic,))


@final
class TopicEdits:
    """Coalesce opposite choices per topic while storage is unavailable."""

    _edits: dict[str, _Edit]
    __slots__ = ("_edits",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._edits = {}
        return self

    def __bool__(self) -> bool:
        return bool(self._edits)

    def record(
        self, add: tuple[str, ...], remove: tuple[str, ...], observed: int
    ) -> None:
        """Retain the last observed commit for each user action across retries."""
        self._edits.update(dict.fromkeys(add, _Edit(enabled=True, observed=observed)))
        self._edits.update(
            dict.fromkeys(remove, _Edit(enabled=False, observed=observed))
        )

    @staticmethod
    def revision(db: sqlite3.Connection) -> int:
        """Use the database's commit order, independent of wall-clock changes."""
        db.execute(
            "CREATE TABLE IF NOT EXISTS topic_versions "
            "(name TEXT PRIMARY KEY, revision INTEGER NOT NULL)"
        )
        return int(
            db.execute(
                "SELECT COALESCE(MAX(revision), 0) FROM topic_versions"
            ).fetchone()[0]
        )

    def reconcile(self, db: sqlite3.Connection) -> None:
        """Discard only edits superseded since the user made that choice."""
        if not self._edits:
            return
        for topic, revision in db.execute("SELECT name, revision FROM topic_versions"):
            if topic in self._edits and revision > self._edits[topic].observed:
                del self._edits[topic]

    def apply(self, db: sqlite3.Connection, revision: int) -> None:
        """Write each topic independently of changes to unrelated topics."""
        for topic, edit in self._edits.items():
            edit.apply(db, topic, revision)

    def topics(self, *, enabled: bool) -> tuple[str, ...]:
        """Return the pending additions or withdrawals for the local view."""
        return tuple(t for t, edit in self._edits.items() if edit.enabled == enabled)
