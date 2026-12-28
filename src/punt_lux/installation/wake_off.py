"""The one line that says why a click cannot wake Claude Code, and the fix."""

from __future__ import annotations

import os
import socket
import ssl
from typing import final

__all__ = ["WakeOffError"]


@final
class WakeOffError(Exception):
    """Why wake is off. Its string is the whole line a user reads.

    Every word of it is Lux's or the operating system's. Exception messages,
    addresses and server replies can carry a password, so none is ever copied.
    """

    def __str__(self) -> str:
        """Return the line from the two arguments: why, then the fix."""
        why, fix = self.args
        return f"Wake is off: a click will not wake Claude Code because {why}. {fix}"

    @staticmethod
    def system_words(error: object) -> str:
        """Return the operating system's words for *error*, in brackets, or nothing."""
        if isinstance(error, socket.gaierror):
            return f" ({error.strerror})"
        # A TLS error number is not an errno, so it has no words here.
        if isinstance(error, ssl.SSLError) or not isinstance(error, OSError):
            return ""
        return f" ({os.strerror(error.errno)})" if error.errno else ""
