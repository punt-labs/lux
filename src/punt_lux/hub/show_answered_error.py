"""ShowAnsweredError — a show whose request id the Hub already answered unknown."""

from __future__ import annotations

from typing import ClassVar, final

__all__ = ["ShowAnsweredError"]


@final
class ShowAnsweredError(Exception):
    """Raised for a show request the Hub told its owner it knew nothing of.

    The answer is final, so applying the show now would contradict it.
    """

    reason: ClassVar[str] = (
        "this show request was already answered unknown; the Hub applies it never"
    )
