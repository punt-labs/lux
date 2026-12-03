"""Which token started each process the daemon still holds."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

logger = logging.getLogger(__name__)


class LaunchRecord:
    """Name the token behind a held session, for as long as it is held.

    The token memory forgets old launches; a shell that outlives its entry must
    still be named by its token if it survives shutdown.
    """

    _launched_by: dict[str, str]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._launched_by = {}
        return self

    def remember(self, name: str, token: str, held: Iterable[str]) -> None:
        """Record ``token`` for ``name``; forget sessions that are no longer held."""
        keep = set(held)
        self._launched_by = {k: v for k, v in self._launched_by.items() if k in keep}
        if token:
            self._launched_by[name] = token

    def session_of(self, token: str) -> str | None:
        """Return the held session ``token`` started, if the record still has it."""
        for name, launched in self._launched_by.items():
            if launched == token:
                return name
        return None

    def log_survivors(self, survivors: Mapping[str, int]) -> None:
        """Log each surviving shell (session name to pid) with its token."""
        for name, pid in survivors.items():
            logger.error(
                "terminal %s: pid %d survived shutdown (token %s)",
                name,
                pid,
                self._launched_by.get(name) or "none",
            )
