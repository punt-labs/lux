"""Refuse a show that no longer has a pending request or launch."""

from __future__ import annotations

from typing import ClassVar, final

__all__ = ["ExpiredLaunchError", "ShowAnsweredError"]


@final
class ExpiredLaunchError(Exception):
    """The click has no pending window on this connection."""

    reason: ClassVar[str] = "This launch is no longer pending. Click again."


@final
class ShowAnsweredError(Exception):
    """Raised for a show request the Hub told its owner it knew nothing of.

    The answer is final, so applying the show now would contradict it.
    """

    reason: ClassVar[str] = (
        "this show request was already answered unknown; the Hub applies it never"
    )
