"""Persistent introductions scoped to a particular authenticated Display."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from threading import Lock
from typing import Self, final

from punt_lux.wire.mesh.roster import MeshRoster

__all__ = ["RosterCache"]


@final
class RosterCache:
    """A private snapshot per authority and layout; serialize overlapping dials."""

    __slots__ = ("_authority", "_directory")
    _lock = Lock()
    _directory: Path
    _authority: str

    def __new__(cls, directory: Path, authority: str) -> Self:
        if not authority:
            raise ValueError("missing Display authority")
        self = super().__new__(cls)
        self._directory = directory
        self._authority = authority
        return self

    def _path(self, layout_id: str) -> Path:
        key = json.dumps([self._authority, layout_id]).encode()
        return self._directory / f"mesh-{hashlib.sha256(key).hexdigest()}.json"

    def load(self, layout_id: str) -> MeshRoster | None:
        """Read a whole snapshot, returning None only for an absent file."""
        try:
            raw = self._path(layout_id).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        roster = MeshRoster.from_dict(json.loads(raw))
        if roster.layout_id != layout_id:
            raise ValueError("wrong cached layout")
        return roster

    def save(self, roster: MeshRoster) -> None:
        """Reject stale or conflicting snapshots and publish atomically."""
        with self._lock:
            prior = self.load(roster.layout_id)
            if prior == roster:
                return
            if prior and prior.revision >= roster.revision:
                raise ValueError("stale or conflicting mesh revision")
            self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(dir=self._directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump(roster.to_dict(), stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                Path(name).replace(self._path(roster.layout_id))
            finally:
                Path(name).unlink(missing_ok=True)
