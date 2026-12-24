"""Version individual topic choices so a delayed retry cannot undo a newer edit."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    import sqlite3


@dataclass(frozen=True, slots=True)
class _Edit:
    enabled: bool
    observed: int
    issued: int = field(default_factory=time.monotonic_ns)

    def superseded(self, revision: int, issued: int) -> bool:
        """Compare action times only for overlapping edits on this host.

        Pending retries live in memory for one boot. A new edit that already
        observed a commit always supersedes it, even after a clock reset.
        """
        return revision > self.observed and issued >= self.issued

    def apply(self, db: sqlite3.Connection, topic: str, revision: int) -> None:
        """Record this change and its revision in the same transaction."""
        db.execute(
            "INSERT OR REPLACE INTO topic_versions (name, revision, issued) "
            "VALUES (?, ?, ?)",
            (topic, revision, self.issued),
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
            "(name TEXT PRIMARY KEY, revision INTEGER NOT NULL, "
            "issued INTEGER NOT NULL)"
        )
        if "issued" not in {
            row[1] for row in db.execute("PRAGMA table_info(topic_versions)")
        }:
            db.execute(
                "ALTER TABLE topic_versions ADD issued INTEGER NOT NULL DEFAULT 0"
            )
        return int(
            db.execute(
                "SELECT COALESCE(MAX(revision), 0) FROM topic_versions"
            ).fetchone()[0]
        )

    def reconcile(self, db: sqlite3.Connection) -> None:
        """Discard only edits superseded since the user made that choice."""
        for topic, edit in tuple(self._edits.items()):
            row = db.execute(
                "SELECT revision, issued FROM topic_versions WHERE name=?", (topic,)
            ).fetchone()
            if row and edit.superseded(*row):
                del self._edits[topic]

    def apply(self, db: sqlite3.Connection, revision: int) -> None:
        """Write each topic independently of changes to unrelated topics."""
        for topic, edit in self._edits.items():
            edit.apply(db, topic, revision)

    def topics(self, *, enabled: bool) -> tuple[str, ...]:
        """Return the pending additions or withdrawals for the local view."""
        return tuple(t for t, edit in self._edits.items() if edit.enabled == enabled)
