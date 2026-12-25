"""Why the terminal service gave no usable answer, in words for the screen."""

from __future__ import annotations

from dataclasses import dataclass

from punt_lux.pty.daemon_exchange import DaemonUnreachableError, SessionRefusedError


@dataclass(frozen=True, slots=True)
class ServiceFailure:
    """One failed request to the terminal service."""

    error: Exception

    @property
    def reason(self) -> str:
        """What went wrong, to follow a colon; no error number or class name."""
        if isinstance(self.error, SessionRefusedError):
            return str(self.error)
        if isinstance(self.error, DaemonUnreachableError):
            return "the terminal service cannot be reached"
        if isinstance(self.error, TimeoutError):
            return "the terminal service did not answer in time"
        if isinstance(self.error, OSError):
            return "the terminal service closed the connection"
        return "the terminal service sent an answer that cannot be read"
