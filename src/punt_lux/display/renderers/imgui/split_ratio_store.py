"""The first pane's share of one split: what a drag says, else what was kept.

While a divider is held its position lives in the scene's ``WidgetState``, so a
drag costs no file writes; on release it goes to ``SplitPositions``, which keeps
it across new content and a Display restart; with nowhere to keep it, it
stays in the scene's state. Either beats the ratio the program
sent.

The store imposes no layout policy: the pixel floors are each axis's own, and a
band here would snap a legitimate drag back on release. It keeps only a
degenerate guard against ``0``/``1``/``NaN``.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from punt_lux.display.settings.split_positions import SplitPositions

__all__ = ["SplitRatioStore"]

# Degenerate guard only — reject 0/1/NaN, not layout policy.
_MIN_RATIO = 0.01
_MAX_RATIO = 0.99


@final
class SplitRatioStore:
    """Read and write one split's first-pane share."""

    _element_id: str
    _key: str
    _positions: SplitPositions | None  # PY-TS-14: None keeps no divider
    _scene_id: str
    _state: WidgetState
    __slots__ = ("_element_id", "_key", "_positions", "_scene_id", "_state")

    def __new__(
        cls,
        state: WidgetState,
        element_id: str,
        positions: SplitPositions | None,  # PY-TS-14: None keeps no divider
        scene_id: str,
    ) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._element_id = element_id
        self._key = f"{element_id}{WidgetState.SPLIT_RATIO_SUFFIX}"
        self._positions = positions
        self._scene_id = scene_id
        return self

    def ratio(self, default: float) -> float:
        """Return the share in force, or ``default`` for a divider never moved.

        A non-finite corrupted slot counts as unset; the result is confined to
        ``(0, 1)``.
        """
        kept = default
        if self._positions is not None:
            kept = self._positions.ratio(self._scene_id, self._element_id, default)
        stored = self._state.get_float(self._key, kept)
        return self._clamp(stored if math.isfinite(stored) else kept)

    def set_ratio(self, value: float) -> None:
        """Take the share a drag asks for; ignore non-finite garbage."""
        if math.isfinite(value):
            self._state.set(self._key, self._clamp(value))

    def keep(self) -> None:
        """Remember a dragged share, once the divider has been let go."""
        dragged = self._state.get_float(self._key, math.nan)
        if self._positions is None or not math.isfinite(dragged):
            return
        self._positions.keep(self._scene_id, self._element_id, dragged)
        self._state.discard(self._key)

    @staticmethod
    def _clamp(value: float) -> float:
        """Confine a finite fraction to the degenerate guard band ``(0, 1)``."""
        return min(max(value, _MIN_RATIO), _MAX_RATIO)
