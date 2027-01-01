"""Persist opt-in and pending withdrawal separately from received introductions."""

from __future__ import annotations

import hashlib
import logging
from threading import RLock, Timer
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.wire.model.messages.connect_message import MeshDeclaration

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["RosterIntent"]
logger = logging.getLogger(__name__)


@final
class RosterIntent:
    """An unsaved withdrawal takes precedence until a newer choice succeeds."""

    __slots__ = ("_intent", "_key", "_marker")
    _intent: RosterFile
    _marker: RosterFile
    _key: Path
    _lock = RLock()
    _pending: ClassVar[dict[Path, MeshDeclaration]] = {}
    _warnings: ClassVar[dict[Path, str]] = {}

    def __new__(cls, directory: Path, authority: str) -> Self:
        self = super().__new__(cls)
        ident = hashlib.sha256(authority.encode()).hexdigest()
        self._key = directory / f"consent-{ident}.json"
        self._intent = RosterFile(self._key)
        self._marker = RosterFile(directory / f"withdraw-{ident}.json")
        return self

    @property
    def warning(self) -> str:
        """Return the current persistence warning for both CLI and runtime."""
        with self._lock:
            return (
                self._warnings.get(self._key, "") if self._key in self._pending else ""
            )

    def _saved(self) -> None:
        self._pending.pop(self._key, None)
        self._warnings.pop(self._key, None)

    def read(self) -> MeshDeclaration | None:
        """Return a pending withdrawal first, including after a partial save."""
        with self._lock:
            if pending := self._pending.get(self._key):
                return pending
            try:
                marker = self._marker.read()
                if marker is not None:
                    return self._withdrawal(marker)
            except (ValueError, OSError):
                return self._withdrawal(self._intent.read())
            raw = self._intent.read()
            return None if raw is None else MeshDeclaration.from_dict(raw)

    @staticmethod
    def _withdrawal(raw: object) -> MeshDeclaration:
        choice = MeshDeclaration.from_dict(raw)
        if choice.action != "withdraw":
            raise ValueError("invalid withdrawal marker")
        return choice

    def _previous(self, choice: MeshDeclaration) -> MeshDeclaration | None:
        try:
            return self.read()
        except (OSError, ValueError):
            if choice.action != "withdraw":
                raise
            logger.warning("Replacing unreadable Room consent with withdrawal")
            return None

    def configure(self, choice: MeshDeclaration) -> None:
        """Apply a newer explicit choice, refusing stale re-enablement."""
        with self._lock:
            prior = self._previous(choice)
            if prior == choice:
                return
            if prior and choice.generation <= prior.generation:
                raise ValueError("stale mesh consent")
            if choice.action == "withdraw":
                self._pending[self._key] = choice
                self._withdraw(choice, 1)
            else:
                self._intent.replace(choice.to_dict())
                self._marker.clear()
                self._saved()

    def _withdraw(self, choice: MeshDeclaration, delay: int) -> None:
        with self._lock:
            if self._pending.get(self._key) != choice:
                return
            failures = 0
            for file in (self._marker, self._intent):
                try:
                    file.replace(choice.to_dict())
                except OSError:
                    failures += 1
            if not failures:
                self._saved()
                return
            self._retry(choice, delay, failures)

    def _retry(self, choice: MeshDeclaration, delay: int, failures: int) -> None:
        if failures == 2:
            warning = (
                "Neither save succeeded. A restart may restore the previous choice. "
                "Retrying automatically; check write access to the Hub directory."
            )
            logger.error("Room sharing off. %s", warning)
        else:
            warning = "Withdrawal partly saved; retrying automatically."
            logger.warning("Room sharing off. %s", warning)
        self._warnings[self._key] = warning
        timer = Timer(delay, self._withdraw, args=(choice, min(30, 2 * delay)))
        timer.daemon = True
        timer.start()
