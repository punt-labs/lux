"""The sessions a daemon holds, with the ids and labels that name them."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.pty.screen_uncapturable import ScreenUncapturableError
from punt_lux.pty.session_ids import SessionIds
from punt_lux.pty.session_labels import SessionLabels
from punt_lux.pty.session_name import SessionName
from punt_lux.pty.session_refusal import SessionNotFoundError
from punt_lux.pty.session_revival import SessionRevival
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.terminal.boot_clock import BootClock
from punt_lux.terminal.snapshot import ContinuationExhaustedError

if TYPE_CHECKING:
    from punt_lux.pty.launcher import Launcher
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.pty.session import TerminalSession
    from punt_lux.wire.stream.new_request import NewRequest


class LiveSessions:
    """Own the session map, the id sequence and which label names which session."""

    _sessions: dict[str, TerminalSession]
    _ids: SessionIds
    _labels: SessionLabels
    _clock: Callable[[], float]
    _next_look: float
    _renamed: list[str]

    # How often each shell's foreground leader is looked at.
    LOOK_S: ClassVar[float] = 0.25

    def __new__(cls, clock: Callable[[], float] = time.monotonic) -> Self:
        self = super().__new__(cls)
        self._clock, self._next_look, self._renamed = clock, 0.0, []
        self._sessions = {}
        self._ids = SessionIds.fresh()
        self._labels = SessionLabels()
        return self

    def record(self) -> dict[str, object]:
        """Return the id sequence and every session still shown, for a hand-over.

        Raises:
            ScreenUncapturableError: A screen is mid-sequence beyond what is
                tracked.
        """
        sessions = [self._record_of(s) for s in self._sessions.values() if s.live]
        return {"ids": self._ids.record(), "sessions": sessions}

    @staticmethod
    def _record_of(session: TerminalSession) -> dict[str, object]:
        try:
            return session.record()
        except ContinuationExhaustedError as error:
            raise ScreenUncapturableError.of(session.label) from error

    @classmethod
    def from_record(
        cls, fields: RecordFields, clock: Callable[[], float] = time.monotonic
    ) -> Self:
        """Hold the sessions a hand-over record carries, under their own ids."""
        self = cls(clock)
        self._ids = SessionIds.from_record(fields.child("ids"))
        for item in fields.children("sessions"):
            self.add(SessionRevival.revive(item))
        return self

    def __len__(self) -> int:
        return len(self._sessions)

    def __iter__(self) -> Iterator[TerminalSession]:
        return iter(tuple(self._sessions.values()))

    def __contains__(self, name: object) -> bool:
        return name in self._sessions

    def finished(self) -> tuple[TerminalSession, ...]:
        """Return the sessions whose program ended or whose IO failed."""
        return tuple(s for s in self._sessions.values() if s.finished)

    def live_session(self, name: str) -> TerminalSession | None:
        """Return ``name`` while it runs or is held; else ``None``."""
        session = self._sessions.get(name)
        return session if session is not None and session.live else None

    def spec(
        self, request: NewRequest, launcher: Launcher
    ) -> tuple[SessionSpec, SessionName]:
        """Name a session about to start: a fresh id and a label no other reserves."""
        asked = SessionName.spelled(request.label)
        label = self._labels.unique(asked, launcher.name)
        if asked:
            naming = SessionName.given(label)
        elif launcher.name:
            naming = SessionName.launched(label)
        else:
            naming = SessionName(label)
        # The retry ledger keeps the original key. A running session and its
        # hand-over record keep the resolved name, independent of menu edits.
        resolved = replace(request, launcher=launcher.name)
        spec = SessionSpec(self._ids.next(), resolved, launcher, BootClock.seconds())
        return spec, naming

    def add(self, session: TerminalSession) -> None:
        """Hold ``session`` and reserve its label."""
        self._renamed += self._labels.claim(session)
        self._sessions[session.name] = session

    def renames(self) -> tuple[str, ...]:
        """Follow each shell's program; return the sessions renamed since asked."""
        renamed, self._renamed = self._renamed, []
        if (now := self._clock()) >= self._next_look:
            self._next_look = now + self.LOOK_S
            renamed += [
                session.name
                for session in self._sessions.values()
                if session.running
                and not session.naming.is_launchers
                and self._follow(session)
            ]
        return tuple(n for n in dict.fromkeys(renamed) if n in self._sessions)

    def rename(self, name: str, typed: str) -> str:
        """Give ``name`` what a person typed and return the label it now shows.

        A blank ``typed`` clears the typed name, so the program's shows again.

        Raises:
            SessionNotFoundError: No running or held session is ``name``.
            SessionRejectedError: The name cannot be taken.
        """
        session = self.live_session(name)
        if session is None:
            raise SessionNotFoundError("this terminal has closed")
        label, before = SessionName.spelled(typed), session.label
        # A followed name keeps its number while its base holds, so asking for
        # what is already typed, nothing included, must not look again.
        if label == session.naming.typed:
            return before
        renumbered = self._labels.type_as(name, label)
        if not label and session.running:
            self._follow(session)
        self._renamed += renumbered
        if session.label != before:
            self._renamed.append(name)
        return session.label

    def _follow(self, session: TerminalSession) -> bool:
        """Look at ``session``'s program; return whether its label changed."""
        # Asked even under a typed name, so the watch stays current and clearing
        # that name shows the right program at once.
        return self._labels.follow(session.name, session.followed_name())

    def get(self, name: str) -> TerminalSession:
        """Return the held session ``name``; ``KeyError`` when none is held."""
        return self._sessions[name]

    def running(self, name: str) -> TerminalSession:
        """Return ``name`` while it is live; a finished or unknown id is refused."""
        session = self._sessions.get(name)
        if session is None or session.finished:
            raise SessionNotFoundError(f"unknown session {name}")
        return session

    def remove(self, name: str) -> None:
        """Stop holding ``name`` and free its label."""
        del self._sessions[name]
        self._labels.release(name)
