"""StreamEndedError -- a client's stream is over or unusable."""

from __future__ import annotations

__all__ = ["StreamEndedError"]


class StreamEndedError(Exception):
    """The client's stream is over or unusable; ``str`` says why."""
