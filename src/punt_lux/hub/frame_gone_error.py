"""FrameGoneError — a push into a frame that holds no content."""

from __future__ import annotations

from typing import final

__all__ = ["FrameGoneError"]


@final
class FrameGoneError(Exception):
    """Raised for a numbered push into a frame that holds no content.

    A push updates a frame the owner showed; it never opens one. The user may have
    ended the frame, or the Hub may have restarted, and either way a push must not
    bring it back.
    """
