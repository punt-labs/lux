"""Labels of live sessions: unique per daemon, freed when the session goes."""

from __future__ import annotations

from itertools import chain, count
from typing import Protocol, Self

from punt_lux.pty.session_refusal import SessionRejectedError


class Labelled(Protocol):
    """Something that holds a label on behalf of a session id."""

    @property
    def name(self) -> str: ...

    @property
    def label(self) -> str: ...


class SessionLabels:
    """Own which label names which live session."""

    _live: dict[str, str]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._live = {}
        return self

    def unique(self, requested: str, launcher: str = "") -> str:
        """Return the label a new session will carry.

        An empty request takes the launcher's name, then ``name (2)``; a plain
        shell takes ``Terminal N``. Either way the lowest number no live session
        holds is used. A requested label that a live session holds is refused.
        """
        if not requested:
            return self._next_default(launcher)
        if requested in self._live:
            raise SessionRejectedError(f"label {requested!r} is already in use")
        return requested

    def claim(self, holder: Labelled) -> None:
        """Record that ``holder`` holds its label."""
        if holder.label in self._live:
            raise SessionRejectedError(f"label {holder.label!r} is already in use")
        self._live[holder.label] = holder.name

    def release(self, session: str) -> None:
        """Free the label ``session`` holds, if any."""
        self._live = {
            label: owner for label, owner in self._live.items() if owner != session
        }

    def _next_default(self, launcher: str) -> str:
        first = launcher or "Terminal 1"
        # Joined, not formatted: a launcher's name may hold braces.
        stem, end = (f"{launcher} (", ")") if launcher else ("Terminal ", "")
        numbered = (f"{stem}{number}{end}" for number in count(2))
        return next(it for it in chain((first,), numbered) if it not in self._live)
