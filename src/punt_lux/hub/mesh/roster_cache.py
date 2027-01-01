"""Persistent introductions scoped to a particular authenticated Display."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Self, final

from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.wire.mesh.roster import MeshFields, MeshRoster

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

    def _file(self, layout_id: str) -> RosterFile:
        key = json.dumps([self._authority, layout_id]).encode()
        return RosterFile(
            self._directory / f"mesh-{hashlib.sha256(key).hexdigest()}.json"
        )

    def load(self, layout_id: str, *, consent: int | None = None) -> MeshRoster | None:
        """Read a whole snapshot, optionally requiring the active consent."""
        raw = self._file(layout_id).read()
        if raw is None:
            return None
        fields = MeshFields.mapping(raw, 3)
        if fields.get("authority") != self._authority:
            raise ValueError("wrong cached authority")
        if consent is not None and fields.get("consent") != consent:
            return None
        roster = MeshRoster.from_dict(fields.get("roster"))
        if roster.layout_id != layout_id:
            raise ValueError("wrong cached layout")
        return roster

    def save(
        self,
        roster: MeshRoster,
        *,
        consent: int = 0,
        active: Callable[[], bool] = lambda: True,
    ) -> None:
        """Reject stale or conflicting snapshots and publish atomically."""
        with self._lock:
            prior = self.load(roster.layout_id)
            if prior == roster and self.load(roster.layout_id, consent=consent):
                return
            if prior and prior != roster and prior.revision >= roster.revision:
                raise ValueError("stale or conflicting mesh revision")
            self._file(roster.layout_id).replace(
                {
                    "authority": self._authority,
                    "consent": consent,
                    "roster": roster.to_dict(),
                },
                active=active,
            )
