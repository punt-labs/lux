"""Transfer process ownership only after its authoritative parser is constructed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.pty.session import TerminalSession
from punt_lux.pty.spawn_failure import ProcessLeftBehindError

if TYPE_CHECKING:
    from punt_lux.pty.process_factory import ProcessCreator
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.pty.process_retirement import ProcessRetirement
    from punt_lux.pty.session_spec import SessionSpec
    from punt_lux.pty.token_admission import Admission


class SessionBirth:
    _factory: ProcessCreator
    _pending: ProcessRetirement

    def __new__(cls, factory: ProcessCreator, pending: ProcessRetirement) -> Self:
        self = super().__new__(cls)
        self._factory, self._pending = factory, pending
        return self

    def start(self, spec: SessionSpec, admission: Admission) -> TerminalSession:
        """Fork ``spec``'s process and build its session, reporting to ``admission``.

        A fork that fails withdraws the admission: no process exists, so the
        caller may retry. A process that forked and could not be cleaned up, or a
        session that fails after the fork, leaves it held, because the process may
        still be running.
        """
        try:
            process = self._factory(spec.request)
        except ProcessLeftBehindError as left:
            admission.forked(left.pid)
            self._pending.adopt(spec.name, left)
            raise
        except BaseException:
            admission.rollback()
            raise
        return self._seat(spec, process, admission)

    def _seat(
        self, spec: SessionSpec, process: ProcessPort, admission: Admission
    ) -> TerminalSession:
        """Build the session of a process that forked, or fail the start."""
        admission.forked(process.pid)
        self._pending.add(spec.name, process)
        try:
            session = TerminalSession(spec, process)
        except BaseException as error:
            failure = self._failed_start(spec.name, process, error)
            if failure is error:
                raise
            raise failure from error
        self._pending.forget(spec.name)
        admission.bind(spec.identity())
        return session

    def _failed_start(
        self, name: str, process: ProcessPort, error: BaseException
    ) -> BaseException:
        """End the process of a start that failed; return what to raise.

        An ordinary error becomes ``ProcessLeftBehindError``: the token that
        started the process holds no session, so a retry cannot succeed. A cleanup
        that fails too joins the original error in the group it is raised from, and
        the process stays held. A signal or exit request is returned unchanged.
        """
        try:
            self._pending.stop(name)
        except (OSError, RuntimeError) as cleanup:
            error = BaseExceptionGroup(
                "session creation and cleanup failed", [error, cleanup]
            )
        if isinstance(error, Exception):
            return ProcessLeftBehindError(process.pid, str(error), process)
        return error
