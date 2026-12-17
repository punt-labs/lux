"""LogFollow — whether one log's view is pinned to its newest line.

Following is Display-local view state (DES-046): a user who scrolls up pauses it
and one who scrolls back to the bottom resumes it, with no Hub round-trip. The
decision is read from the scroll position the previous frame left, before this
frame adds lines, so a burst of new lines never reads as the user leaving the
bottom.
"""

from __future__ import annotations

from typing import Self, final

from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["LogFollow"]

# Sub-pixel scroll positions and rounding must not read as "scrolled away".
_BOTTOM_SLACK = 1.0


@final
class LogFollow:
    """Track whether one log is pinned to the bottom of its scroll region."""

    _state: WidgetState
    _key: str
    __slots__ = ("_key", "_state")

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = f"{element_id}{WidgetState.LOG_STICK_SUFFIX}"
        return self

    def is_pinned(self, scroll_y: float, scroll_max_y: float) -> bool:
        """Record and return whether the view sits at the bottom.

        ``scroll_y`` and ``scroll_max_y`` are the region's position and extent
        as the previous frame left them. A log that has not painted yet has
        both ``0`` and is pinned, so it opens at its newest line.
        """
        pinned = scroll_y >= scroll_max_y - _BOTTOM_SLACK
        self._state.set(self._key, pinned)
        return pinned
