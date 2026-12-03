"""Daemon-owned named sessions, independent of viewer and socket lifetimes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.pty.fault import SessionFault
from punt_lux.pty.launch_record import LaunchRecord
from punt_lux.pty.live_sessions import LiveSessions
from punt_lux.pty.new_tokens import NewTokens
from punt_lux.pty.process_factory import ProcessCreator, ProcessFactory
from punt_lux.pty.process_retirement import ProcessRetirement
from punt_lux.pty.session_birth import SessionBirth
from punt_lux.pty.session_refusal import (
    SessionError,
    SessionNotFoundError,
    UnknownSessionError,
)

if TYPE_CHECKING:
    from punt_lux.pty.session import TerminalSession
    from punt_lux.terminal.output import OutputChunk
    from punt_lux.wire.stream.new_request import NewRequest


class SessionCore:
    """One authoritative map, with explicit session removal and bounded count."""

    _live: LiveSessions
    _pending: ProcessRetirement
    _birth: SessionBirth
    _tokens: NewTokens
    _record: LaunchRecord
    _limit: int

    def __new__(
        cls,
        factory: ProcessCreator = ProcessFactory.start,
        *,
        limit: int = 16,
        token_cap: int = 256,
    ) -> Self:
        if limit < 1:
            raise ValueError("session limit must be positive")
        self = super().__new__(cls)
        self._live = LiveSessions()
        self._pending = ProcessRetirement()
        self._birth = SessionBirth(factory, self._pending)
        self._tokens = NewTokens(token_cap)
        self._record = LaunchRecord()
        self._limit = limit
        return self

    def repeat(self, request: NewRequest) -> dict[str, object] | None:
        """Return the terminal ``request``'s token already started, if it did.

        Raises:
            SessionRejectedError: The token started a process with no session.
        """
        original = self._tokens.repeat(request)
        # The memory ages out entries; a shell that still runs keeps its token.
        name = (
            str(original["session"]) if original else self._record.session_of(request)
        )
        if name is not None and name in self._live:
            return self.get(name).describe()
        return original

    def create(self, request: NewRequest) -> TerminalSession:
        """Start a new session under a fresh id and a unique label."""
        if len(self._live) + len(self._pending) >= self._limit:
            raise SessionError("terminal session limit reached")
        spec = self._live.spec(request)
        try:
            session = self._birth.start(spec, self._tokens.admit(request))
        except Exception:
            if self._pending.contains(spec.name):
                # A process the start could not end: name its token for shutdown.
                self._record.remember(spec.name, request, self._held_names())
            raise
        self._live.add(session)
        self._record.remember(session.name, request, self._held_names())
        return session

    def _held_names(self) -> set[str]:
        """Every session the daemon still owns, live or in cleanup."""
        return {s.name for s in self._live} | set(self._pending.survivors())

    def attach(self, name: str) -> TerminalSession:
        """Return the running session ``name``; resuming never starts a shell."""
        return self._live.running(name)

    @property
    def finished(self) -> tuple[TerminalSession, ...]:
        """Sessions that ended or failed and are not yet removed."""
        return self._live.finished()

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

    def resize(self, name: str, cols: int, rows: int) -> bool:
        """Resize ``name``; a session that is not running has no size left to change."""
        session = self._live.running_session(name)
        return session is not None and session.resize(cols, rows)

    def write(self, name: str, data: bytes) -> None:
        """Send input to ``name``; input for a session not running is dropped."""
        if (session := self._live.running_session(name)) is not None:
            session.write(data)

    def describe(self) -> list[dict[str, object]]:
        return [session.describe() for session in self._live] + self._pending.describe()

    def kill(self, name: str) -> None:
        """Stop IO now; retain process ownership until pump-driven cleanup finishes."""
        if self._pending.contains(name):
            self._pending.stop(name)
            return
        try:
            session = self._live.get(name)
        except KeyError as error:
            raise SessionNotFoundError(f"unknown terminal session {name}") from error
        process = session.close()
        self._live.remove(name)
        self._pending.add(name, process)
        self._pending.stop(name)

    def close(self) -> None:
        """Attempt every session; keep failed closures tracked for a retry."""
        failures: list[Exception] = []
        for session in self._live:
            try:
                self.kill(session.name)
            except (OSError, RuntimeError) as error:
                failures.append(error)
        failures.extend(self._pending.close())
        survivors = self._pending.survivors()
        survivors.update({session.name: session.pid for session in self._live})
        self._record.log_survivors(survivors)
        if failures:
            raise ExceptionGroup("terminal session shutdown failed", failures)
