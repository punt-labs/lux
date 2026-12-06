"""Process creation boundary, separate from named-session ownership."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from punt_lux.pty.holder import PtyHolder

if TYPE_CHECKING:
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.pty.session_spec import SessionSpec

type ProcessCreator = Callable[[SessionSpec], ProcessPort]


class ProcessFactory:
    """Start the login shell; a request names a launcher, never a command line."""

    # Set in every shell the daemon starts to that shell's own session id.
    SESSION_ENVIRONMENT = "LUX_TERM_SESSION"

    @staticmethod
    def start(spec: SessionSpec) -> ProcessPort:
        return PtyHolder(
            cols=spec.cols,
            rows=spec.rows,
            environment={ProcessFactory.SESSION_ENVIRONMENT: spec.name},
        )
