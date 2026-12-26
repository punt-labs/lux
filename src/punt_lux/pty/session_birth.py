"""Transfer process ownership only after its authoritative parser is constructed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.pty.program_watch import ProgramWatch
from punt_lux.pty.session import TerminalSession
from punt_lux.pty.spawn_failure import ProcessLeftBehindError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.pty.process_factory import ProcessCreator
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.pty.process_retirement import ProcessRetirement
    from punt_lux.pty.session_name import SessionName
    from punt_lux.pty.session_spec import SessionSpec
    from punt_lux.pty.token_admission import Admission


class SessionBirth:
    _factory: ProcessCreator
    _pending: ProcessRetirement
    _clock: Callable[[], float]

    def __new__(
        cls,
        factory: ProcessCreator,
        pending: ProcessRetirement,
        clock: Callable[[], float],
    ) -> Self:
        self = super().__new__(cls)
        self._factory, self._pending, self._clock = factory, pending, clock
        return self

    def start(
        self, spec: SessionSpec, naming: SessionName, admission: Admission
    ) -> TerminalSession:
        """Fork ``spec``'s process and build its session, reporting to ``admission``.

        A fork that fails withdraws the admission: no process exists, so the
        caller may retry. A process that forked and could not be cleaned up, or a
        session that fails after the fork, leaves it held, because the process may
        still be running.
        """
        try:
            process = self._factory(spec)
        except ProcessLeftBehindError as left:
            admission.forked(left.pid)
            self._pending.adopt(spec.name, left)
            raise
        except BaseException:
            admission.rollback()
            raise
        return self._seat(spec, naming, process, admission)

    def _seat(
        self,
        spec: SessionSpec,
        naming: SessionName,
        process: ProcessPort,
        admission: Admission,
    ) -> TerminalSession:
        """Build the session of a process that forked, or fail the start."""
        admission.forked(process.pid)
        self._pending.add(spec.name, process)
        try:
            session = TerminalSession(
                spec, process, ProgramWatch(process, naming, self._clock)
            )
        except BaseException as error:
            failure = self._failed_start(spec.name, process, error)
            if failure is error:
                raise
            raise failure from failure.__cause__
        self._pending.forget(spec.name)
        admission.bind(session.identity())
        return session

    def _failed_start(
        self, name: str, process: ProcessPort, error: BaseException
    ) -> BaseException:
        """End the process of a start that failed; return what to raise.

        A signal or exit request is returned unchanged. An ordinary error becomes
        ``ProcessLeftBehindError``, caused by that error, or by the group of it and
        the cleanup error when the process could not be ended either. The token
        that started the process holds no session, so a retry cannot succeed.
        Both errors go to the log, with the line a left-behind process always gets;
        a process that is still running stays held, as it was added before the
        session was built.
        """
        try:
            self._pending.stop(name)
        except (OSError, RuntimeError) as cleanup:
            error = BaseExceptionGroup(
                "session creation and cleanup failed", [error, cleanup]
            )
        if not isinstance(error, Exception):
            return error
        left = ProcessLeftBehindError(process.pid, str(error), process)
        left.__cause__ = error
        self._pending.report(name, left)
        return left
