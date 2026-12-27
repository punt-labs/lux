"""The lock and listening socket a daemon hands to its new code."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from punt_lux.terminal.daemon_claim import DaemonClaim
from punt_lux.terminal.local_endpoint import LocalEndpoint

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields


@dataclass(frozen=True, slots=True)
class HeldSocket:
    """Where a daemon listens, as recorded; reading it touches no descriptor."""

    _lock: int
    _listener: int
    _path: Path
    _identity: tuple[int, int]

    @classmethod
    def holding(cls, claim: DaemonClaim, endpoint: LocalEndpoint) -> Self:
        """Return where a daemon holding ``claim`` listens on ``endpoint``."""
        return cls(
            claim.descriptor,
            endpoint.listener.fileno(),
            endpoint.path,
            endpoint.identity,
        )

    def record(self) -> dict[str, object]:
        """Return the fields a hand-over carries."""
        device, inode = self._identity
        return {
            "lock": self._lock,
            "listener": self._listener,
            "socket": str(self._path),
            "device": device,
            "inode": inode,
        }

    @classmethod
    def from_record(cls, fields: RecordFields) -> Self:
        return cls(
            fields.integer("lock"),
            fields.integer("listener"),
            Path(fields.text("socket")),
            (fields.integer("device"), fields.integer("inode")),
        )

    def claim(self) -> DaemonClaim:
        """Hold the claim whose descriptor ``exec`` left open."""
        return DaemonClaim.inherited(self._lock)

    def endpoint(self) -> LocalEndpoint:
        """Serve the listener ``exec`` left open."""
        return LocalEndpoint.inherited(self._path, self._listener, self._identity)
