"""DisplayLinkage — an observed classification of the Hub's display link.

Four states, purely derived from two facts the Hub already has: whether a
display is connected, and whether any content is live. There is no stored
transition state here -- the display's process lifecycle belongs entirely to
the user and the service supervisor, never to this enum.
"""

from __future__ import annotations

from enum import Enum, auto

__all__ = ["DisplayLinkage"]


class DisplayLinkage(Enum):
    """Describe the display connection without changing it."""

    DISCONNECTED = auto()  # no display connected; nothing held either
    HELD = auto()  # no display connected; content is waiting
    CONNECTED_IDLE = auto()  # display connected; nothing live to show
    CONNECTED_ACTIVE = auto()  # display connected; live content is rendering

    @classmethod
    def classify(cls, *, connected: bool, live_scene_count: int) -> DisplayLinkage:
        """Classify from two observed facts -- no stored transition state.

        Not ``-> Self``: pyright types each ``cls.MEMBER`` as its own literal,
        never as ``Self``, so the plain class name is what both checkers accept.
        """
        # Each row is indexed by whether any content is live: False, then True.
        when_disconnected = cls.DISCONNECTED, cls.HELD
        when_connected = cls.CONNECTED_IDLE, cls.CONNECTED_ACTIVE
        return (when_disconnected, when_connected)[connected][live_scene_count > 0]
