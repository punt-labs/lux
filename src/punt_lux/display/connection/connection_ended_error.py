"""ConnectionEndedError -- a client connection that can go on no longer."""

from __future__ import annotations

__all__ = ["ConnectionEndedError"]


class ConnectionEndedError(Exception):
    """The client's connection is over; ``str`` says why."""
