"""Labels of live sessions: unique per daemon, freed when the session goes."""

from __future__ import annotations

from itertools import chain, count
from typing import Protocol, Self

from punt_lux.pty.session_name import SessionName
from punt_lux.pty.session_refusal import SessionRejectedError


class Labelled(Protocol):
    """A session id and the names that session holds."""

    @property
    def name(self) -> str: ...

    @property
    def naming(self) -> SessionName: ...


class SessionLabels:
    """Own which label names which live session."""

    _live: dict[str, SessionName]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._live = {}
        return self

    def unique(self, requested: str, launcher: str = "") -> str:
        """Return the label a new session will be born with.

        An empty request takes the launcher's name, then ``name (2)``; a plain
        shell takes ``Terminal N``. Either way the lowest number no live session
        reserves is used. A requested label that a session reserves is refused.
        A followed program's name never blocks either.
        """
        reserved = self._reserved()
        if not requested:
            return self._next_default(launcher, reserved)
        if requested in reserved:
            raise SessionRejectedError(f"label {requested!r} is already in use")
        return requested

    def claim(self, holder: Labelled) -> tuple[str, ...]:
        """Record ``holder``'s names; return the followers this renumbered."""
        claimed = holder.naming.reserved
        if claimed & self._reserved():
            raise SessionRejectedError(
                f"label {holder.naming.label!r} is already in use"
            )
        self._live[holder.name] = holder.naming
        return self._make_way(holder.name, claimed)

    def type_as(self, session: str, label: str) -> tuple[str, ...]:
        """Give ``session`` a typed label; an empty one takes it away.

        Returns the followers this renumbered.

        Raises:
            SessionRejectedError: Another session reserves ``label``.
        """
        others = (n for key, n in self._live.items() if key != session)
        if any(label in other.reserved for other in others):
            raise SessionRejectedError("already in use")
        self._live[session].type_as(label)
        return self._make_way(session, {label} - {""})

    def follow(self, session: str, base: str) -> bool:
        """Name ``session`` after ``base``; return whether its label changed.

        The session keeps its number while its base name holds, and otherwise
        takes the lowest free one. An empty ``base`` returns it to its birth name.
        """
        naming = self._live[session]
        if not naming.follows:
            return False
        before = naming.label
        taken = self._taken_from(session)
        if not base:
            naming.follow("")
        elif base != naming.base or before in taken:
            number = next(
                n for n in count(1) if SessionName.numbered(base, n) not in taken
            )
            naming.follow(base, number)
        return naming.label != before

    def release(self, session: str) -> None:
        """Free the labels ``session`` holds, if any."""
        self._live.pop(session, None)

    def _make_way(
        self, holder: str, claimed: set[str] | frozenset[str]
    ) -> tuple[str, ...]:
        """Renumber every follower showing a label ``holder`` now claims."""
        return tuple(
            session
            for session, naming in self._live.items()
            if session != holder
            and naming.label in claimed
            and self.follow(session, naming.base)
        )

    def _taken_from(self, session: str) -> set[str]:
        """Every label shown or reserved by a session other than ``session``."""
        others = [other for key, other in self._live.items() if key != session]
        return {label for other in others for label in {other.label, *other.reserved}}

    def _reserved(self) -> set[str]:
        return {label for naming in self._live.values() for label in naming.reserved}

    @staticmethod
    def _next_default(launcher: str, reserved: set[str]) -> str:
        first = launcher or "Terminal 1"
        # Joined, not formatted: a launcher's name may hold braces.
        stem, end = (f"{launcher} (", ")") if launcher else ("Terminal ", "")
        numbered = (f"{stem}{number}{end}" for number in count(2))
        return next(it for it in chain((first,), numbered) if it not in reserved)
