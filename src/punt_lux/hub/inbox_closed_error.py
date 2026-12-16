"""``InboxClosedError`` -- a wait's session ended while it was parked."""

from __future__ import annotations

from typing import final

__all__ = ["InboxClosedError"]


@final
class InboxClosedError(LookupError):
    """Raised to a wait whose inbox closed: the session's inbox no longer exists."""
