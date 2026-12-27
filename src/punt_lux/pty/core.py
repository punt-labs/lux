"""Daemon-owned named sessions, independent of viewer and socket lifetimes."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Self

from punt_lux.pty.fault import SessionFault
from punt_lux.pty.launcher_catalogue import LauncherCatalogue
from punt_lux.pty.launcher_file import LauncherFile
from punt_lux.pty.live_sessions import LiveSessions
from punt_lux.pty.process_factory import ProcessCreator, ProcessFactory
from punt_lux.pty.process_retirement import ProcessRetirement
from punt_lux.pty.session_birth import SessionBirth
from punt_lux.pty.session_refusal import (
    SessionError,
    SessionNotFoundError,
    UnknownSessionError,
)
from punt_lux.pty.token_ledger import TokenLedger

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.pty.session import TerminalSession
    from punt_lux.terminal.output import OutputChunk
    from punt_lux.wire.stream.new_request import NewRequest


logger = logging.getLogger(__name__)


class SessionCore:
    """One authoritative map, with explicit session removal and bounded count."""

    _live: LiveSessions
    _pending: ProcessRetirement
    _birth: SessionBirth
    _ledger: TokenLedger
    _limit: int
    _catalogue: LauncherCatalogue
    _clock: Callable[[], float]

    def __new__(
        cls,
        factory: ProcessCreator = ProcessFactory.start,
        *,
        limit: int = 16,
        token_cap: int = 256,
        catalogue: LauncherCatalogue | None = None,  # None: the user's own file
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        if limit < 1:
            raise ValueError("session limit must be positive")
        self = super().__new__(cls)
        self._live, self._clock = LiveSessions(clock), clock
        self._pending = ProcessRetirement()
        self._birth = SessionBirth(factory, self._pending, clock)
        self._ledger = TokenLedger(token_cap)
        self._limit = limit
        self._catalogue = catalogue or LauncherCatalogue(LauncherFile.default())
        return self

    @property
    def launchers(self) -> LauncherCatalogue:
        """The list every ``new`` resolves its launcher name against."""
        return self._catalogue

    @property
    def inherited_descriptors(self) -> tuple[int, ...]:
        """What a hand-over to new daemon code must leave open."""
        sessions = tuple(
            fd for session in self._live for fd in session.inherited_descriptors
        )
        return (*sessions, *self._pending.inherited_descriptors)

    def record(self) -> dict[str, object]:
        """Return the sessions, tokens and endings under way, for a hand-over."""
        return {
            "live": self._live.record(),
            "ending": self._pending.record(),
            "ledger": self._ledger.record(),
            "launchers": self._catalogue.record(),
        }

    @property
    def unrestored(self) -> tuple[str, ...]:
        """Why each screen that would not restore did not."""
        return tuple(s.unrestored for s in self._live if s.unrestored)

    def restore(self, fields: RecordFields) -> None:
        """Take over what a hand-over record carries."""
        self._live = LiveSessions.from_record(fields.child("live"), self._clock)
        self._pending.resume(fields.children("ending"), ProcessFactory.adopt)
        self._ledger.resume(fields.child("ledger"))
        self._catalogue.resume(fields.children("launchers"))

    def repeat(self, request: NewRequest) -> dict[str, object] | None:
        """Return the terminal ``request``'s token already started, if it did.

        Raises:
            SessionRejectedError: The token started a different request, or a
                process that never became a recorded session, or one that cannot
                be ended.
            SessionError: The token's shell is still being ended; retry once it is
                gone, because starting another now would leave two running.
        """
        return self._ledger.repeat(request, self._live, self._pending)

    def create(self, request: NewRequest) -> TerminalSession:
        """Start a new session under a fresh id and a unique label.

        Raises:
            SessionNotFoundError: Nothing lists the request's launcher. It is
                resolved first, so a refused name holds no retry token.
        """
        launcher = self._catalogue.resolve(request.launcher)
        if len(self._live) + len(self._pending) >= self._limit:
            raise SessionError(
                "terminal session limit reached; close a terminal, then try again"
            )
        spec, naming = self._live.spec(request, launcher)
        try:
            session = self._birth.start(spec, naming, self._ledger.admit(request))
        except Exception:
            if self._pending.contains(spec.name):
                # A process the start could not end: name its token for shutdown.
                self._ledger.remember(
                    spec.name, request, self._held_names(), left_behind=True
                )
            else:
                self._ledger.forget_unheld(self._held_names())
            raise
        self._live.add(session)
        self._ledger.remember(session.name, request, self._held_names())
        return session

    def _held_names(self) -> set[str]:
        """Every session the daemon still owns, live or in cleanup."""
        return {s.name for s in self._live} | set(self._pending.survivors())

    def renames(self) -> tuple[str, ...]:
        """Follow each shell's program; return the sessions renamed since asked."""
        return self._live.renames()

    def rename(self, name: str, typed: str) -> str:
        """Give ``name`` a typed name and return the label it now shows.

        Raises:
            SessionNotFoundError: No running or held session is ``name``.
            SessionRejectedError: The name cannot be taken.
        """
        return self._live.rename(name, typed)

    def attach(self, name: str) -> TerminalSession:
        """Return the live session ``name``; resuming never starts a shell."""
        return self._live.running(name)

    @property
    def sessions(self) -> tuple[TerminalSession, ...]:
        """Every session the daemon holds, finished ones included."""
        return tuple(self._live)

    @property
    def finished(self) -> tuple[TerminalSession, ...]:
        """Sessions that ended or failed and are not yet removed."""
        return self._live.finished()

    def end_finished(self) -> None:
        """Remove every ended session now; no viewer outlives a hand-over."""
        for session in self._live.finished():
            try:
                self.kill(session.name)
            except (OSError, RuntimeError):
                logger.exception("terminal %s: still being removed", session.name)

    def holds(self, name: str) -> bool:
        """Whether ``name`` is a live session, as opposed to one in cleanup."""
        return name in self._live

    def get(self, name: str) -> TerminalSession:
        try:
            return self._live.get(name)
        except KeyError as error:
            raise UnknownSessionError(f"unknown terminal session {name}") from error

    def pump(self) -> list[OutputChunk | SessionFault]:
        """Read every session regardless of which viewers are attached."""
        output: list[OutputChunk | SessionFault] = []
        self._pending.pump()
        for session in self._live:
            try:
                chunk = session.pump()
            except (OSError, RuntimeError, BufferError) as error:
                output.append(SessionFault(session.name, str(error)))
                continue
            if chunk.data:
                output.append(chunk)
        return output

    def wake_descriptors(self) -> list[int]:
        """Descriptors of every session that ``pump`` will read this tick."""
        return [fd for session in self._live for fd in session.wake_descriptors()]

    def resize(self, name: str, cols: int, rows: int) -> bool:
        """Resize ``name``; a session neither running nor held keeps its size."""
        session = self._live.live_session(name)
        return session is not None and session.resize(cols, rows)

    def write(self, name: str, data: bytes) -> None:
        """Send input to ``name``; a session that is not running drops it."""
        if (session := self._live.live_session(name)) is not None:
            session.write(data)

    def describe(self) -> list[dict[str, object]]:
        return [session.describe() for session in self._live] + self._pending.describe()

    def kill(self, name: str, until: float | None = None) -> None:
        """Stop IO now; retain process ownership until pump-driven cleanup finishes.

        ``until`` is a ``time.monotonic`` deadline the process signals keep.
        """
        if self._pending.contains(name):
            self._pending.stop(name, until)
            return
        try:
            session = self._live.get(name)
        except KeyError as error:
            raise SessionNotFoundError(f"unknown terminal session {name}") from error
        process = session.close(until)
        self._live.remove(name)
        self._pending.add(name, process)
        self._pending.stop(name, until)

    def close(self) -> None:
        """Attempt every session; keep failed closures tracked for a retry."""
        failures: list[Exception] = []
        # The kills and the cleanup after them share one budget.
        deadline = time.monotonic() + ProcessRetirement.BUDGET_S
        for session in self._live:
            try:
                self.kill(session.name, deadline)
            except (OSError, RuntimeError) as error:
                failures.append(error)
        failures.extend(self._pending.close(deadline))
        survivors = self._pending.survivors()
        survivors.update({session.name: session.pid for session in self._live})
        self._ledger.log_survivors(survivors)
        if failures:
            raise ExceptionGroup("terminal session shutdown failed", failures)
