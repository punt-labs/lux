"""The axis ranges one plot last painted, kept per scene across ImGui frames.

ImPlot owns the live view of an interactive plot: the user pans and zooms it, and
only ImPlot knows the result. The renderer needs that range one frame later to
place whole-number ticks inside it, so this class keeps it in the scene's
``WidgetState`` keyed by the plot's element id. A re-push of the scene resets it
and a removed plot discards it, like every other per-element slot.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Self, cast, final

from imgui_bundle import implot

from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.plot import PlotElement

__all__ = ["PlotViewport"]

type AxisRange = tuple[float, float]

_SLOT_LENGTH = 4  # x_lo, x_hi, y_lo, y_hi


@final
class PlotViewport:
    """Read and write one plot's last painted ``x`` and ``y`` ranges."""

    _state: WidgetState
    _key: str
    __slots__ = ("_key", "_state")

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = f"{element_id}{WidgetState.PLOT_VIEWPORT_SUFFIX}"
        return self

    @classmethod
    def for_plot(cls, state: WidgetState, elem: PlotElement) -> Self:
        """Return the viewport of ``elem``; an anonymous plot is keyed by identity."""
        return cls(state, elem.id or f"anon-{id(elem)}")

    def x_range(self, default: AxisRange) -> AxisRange:
        """Return the last painted x range, or ``default`` before the first paint."""
        return self._range(0, default)

    def y_range(self, default: AxisRange) -> AxisRange:
        """Return the last painted y range, or ``default`` before the first paint."""
        return self._range(2, default)

    def observe(self, elem: PlotElement) -> None:
        """Remember the range ImPlot just painted; a static plot never moves."""
        if elem.view.is_static:
            return
        live = implot.get_plot_limits()
        self.remember(x=(live.x.min, live.x.max), y=(live.y.min, live.y.max))

    def remember(self, *, x: AxisRange, y: AxisRange) -> None:
        """Store the ranges just painted; ignore a range that is not ``lo < hi``."""
        if self._is_range(x) and self._is_range(y):
            self._state.set(self._key, (*x, *y))

    def _range(self, start: int, default: AxisRange) -> AxisRange:
        stored = self._state.get(self._key)
        if not isinstance(stored, tuple):
            return default
        values = cast("tuple[float, ...]", stored)
        if len(values) != _SLOT_LENGTH:
            return default
        return (values[start], values[start + 1])

    @staticmethod
    def _is_range(value: AxisRange) -> bool:
        lo, hi = value
        return math.isfinite(lo) and math.isfinite(hi) and lo < hi
