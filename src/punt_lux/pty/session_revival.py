"""Hold again the sessions that began under the daemon code before this."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from punt_lux.pty.process_factory import ProcessFactory
from punt_lux.pty.program_watch import ProgramWatch
from punt_lux.pty.session import TerminalSession
from punt_lux.pty.session_screen import SessionScreen
from punt_lux.pty.session_spec import SessionSpec

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields


@final
class SessionRevival:
    """Put a session's parts back together from its record."""

    @staticmethod
    def revive(fields: RecordFields) -> TerminalSession:
        """Return the session ``fields`` records, holding its running program."""
        process = ProcessFactory.adopt(fields.child("process"))
        session = TerminalSession(
            SessionSpec.from_record(fields.child("spec")),
            process,
            ProgramWatch.from_record(process, fields.child("watch")),
            SessionScreen.restored(process, fields.child("screen")),
        )
        session.resume(fields)
        return session
