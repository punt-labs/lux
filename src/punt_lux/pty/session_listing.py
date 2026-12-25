"""The daemon's ``list`` reply, decoded into the sessions it names."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Self, cast

from punt_lux.pty.daemon_exchange import SessionRefusedError
from punt_lux.pty.listed_session import ListedSession


class SessionListing:
    """Answer which listed sessions are live, and which live one holds a label."""

    _live: Mapping[str, str]

    def __new__(cls, live: Mapping[str, str]) -> Self:
        self = super().__new__(cls)
        self._live = MappingProxyType(dict(live))
        return self

    @classmethod
    def from_result(cls, result: Mapping[str, object]) -> Self:
        """Decode a ``list`` reply's result.

        Raises:
            SessionRefusedError: The result carries no list of sessions.
        """
        return cls({s.session: s.label for s in cls._rows(result) if s.is_live})

    @staticmethod
    def _rows(result: Mapping[str, object]) -> list[ListedSession]:
        if not isinstance(sessions := result.get("sessions"), list):
            raise SessionRefusedError("luxd-pty answered list without sessions")
        return ListedSession.well_formed(cast("list[object]", sessions))

    @property
    def live(self) -> Mapping[str, str]:
        """The live sessions' labels, by session id."""
        return self._live

    def is_live(self, session: str) -> bool:
        """Say whether ``session`` is listed as running or held."""
        return session in self._live

    def live_under(self, label: str) -> str:
        """Return the live session holding ``label``, or ``""``."""
        return next((s for s, held in self._live.items() if held == label), "")
