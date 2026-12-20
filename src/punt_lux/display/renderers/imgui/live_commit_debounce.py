"""The live input's debounce timer and dirty flag, imgui-free.

A ``commit="live"`` text input commits while the user is still editing, once the
user pauses. This object owns the two facts that decision needs: whether the
buffer holds an edit not yet committed, and whether the pause has lasted the
debounce interval. They are one per-scene ``WidgetState`` slot, the time of the
last uncommitted edit; its presence is the dirty flag. The model is the
``Tick`` / ``LiveCommit`` pair of ``docs/specs/commit_on_idle_reconciliation.tex``.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Final, Self, final

from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["LIVE_COMMIT_DEBOUNCE_S", "LiveCommitDebounce"]

# Short enough that a search feels immediate, long enough that a typed word is
# one commit rather than one per letter.
LIVE_COMMIT_DEBOUNCE_S: Final[float] = 0.15


@final
class LiveCommitDebounce:
    """Track a live input's uncommitted edit and when its commit falls due."""

    _state: WidgetState
    _key: str
    _clock: Callable[[], float]
    _interval: float
    __slots__ = ("_clock", "_interval", "_key", "_state")

    def __new__(
        cls,
        state: WidgetState,
        element_id: str,
        *,
        clock: Callable[[], float] = time.monotonic,
        interval: float = LIVE_COMMIT_DEBOUNCE_S,
    ) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = f"{element_id}{WidgetState.LIVE_COMMIT_EDIT_AT_SUFFIX}"
        self._clock = clock
        self._interval = interval
        return self

    def touch(self) -> None:
        """Record an edit this frame: the buffer is dirty and the pause restarts."""
        self._state.set(self._key, self._clock())

    def is_pending(self) -> bool:
        """Return whether the buffer holds an edit not yet committed."""
        return self._state.get(self._key) is not None

    def is_due(self) -> bool:
        """Return whether a dirty buffer has been quiet for the full interval."""
        edited_at = self._state.get(self._key)
        return edited_at is not None and self._clock() - edited_at >= self._interval

    def clear(self) -> None:
        """Mark the buffer clean: its edit was committed."""
        self._state.discard(self._key)
