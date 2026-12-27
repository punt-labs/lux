"""Process creation boundary, separate from named-session ownership."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from punt_lux.pty.environment import user_environment
from punt_lux.pty.holder import PtyHolder

if TYPE_CHECKING:
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.pty.session_spec import SessionSpec

type ProcessCreator = Callable[[SessionSpec], ProcessPort]


class ProcessFactory:
    """Run the session's launcher; a request names one, never a command line."""

    @staticmethod
    def adopt(record: RecordFields) -> ProcessPort:
        """Take back a program the daemon code before this one started."""
        return PtyHolder.from_record(record)

    @staticmethod
    def start(spec: SessionSpec) -> ProcessPort:
        account = user_environment()
        return PtyHolder(
            spec.launcher.argv(account["SHELL"]),
            directory=spec.launcher.directory(account["HOME"]),
            cols=spec.cols,
            rows=spec.rows,
            environment=spec.shell_environment,
        )
