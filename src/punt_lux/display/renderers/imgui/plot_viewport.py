"""The axis ranges one plot last painted and last configured, kept per scene.

ImPlot owns the live view of an interactive plot: the user pans and zooms it, and
only ImPlot knows the result. The renderer needs that range one frame later to
place whole-number ticks inside it, and needs the limits the producer last asked
for to tell a view the viewer never moved from one they did. Both live in the
scene's ``WidgetState`` keyed by the plot's element id. A re-push of the scene
keeps them, because the producer's update is exactly when they are compared with
the new limits; a removed plot discards them, like every other per-element slot.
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
    """Read and write one plot's painted and configured ``x`` and ``y`` ranges."""

    _state: WidgetState
    _key: str
    _configured_key: str
    __slots__ = ("_configured_key", "_key", "_state")

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = f"{element_id}{WidgetState.PLOT_VIEWPORT_SUFFIX}"
        self._configured_key = f"{element_id}{WidgetState.PLOT_CONFIGURED_SUFFIX}"
        return self

    @classmethod
    def for_plot(cls, state: WidgetState, elem: PlotElement) -> Self:
        """Return the viewport of ``elem``; an anonymous plot is keyed by identity."""
        return cls(state, elem.id or f"anon-{id(elem)}")

    def x_range(self, default: AxisRange) -> AxisRange:
        """Return the last painted x range, or ``default`` before the first paint."""
        return self._range(self._key, 0, default)

    def y_range(self, default: AxisRange) -> AxisRange:
        """Return the last painted y range, or ``default`` before the first paint."""
        return self._range(self._key, 2, default)

    def range(self, axis: int, default: AxisRange) -> AxisRange:
        """Return the last painted range of ``axis``, or ``default``."""
        return self._range(self._key, self._start(axis), default)

    def configure(self, *, x: AxisRange, y: AxisRange) -> None:
        """Record the limits the producer asked for on this frame."""
        if self._is_range(x) and self._is_range(y):
            self._state.set(self._configured_key, (*x, *y))

    def restarts(self, axis: int, limits: AxisRange) -> bool:
        """Return whether new producer ``limits`` must reach ``axis``.

        They must when the producer changed them since the last frame and the
        viewer has not moved the view away from the old limits. A plot that never
        painted has not been moved either.
        """
        start = self._start(axis)
        old = self._range(self._configured_key, start, limits)
        if self._same(old, limits):
            return False
        return self._same(self._range(self._key, start, old), old)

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

    def _range(self, key: str, start: int, default: AxisRange) -> AxisRange:
        stored = self._state.get(key)
        if not isinstance(stored, tuple):
            return default
        values = cast("tuple[float, ...]", stored)
        if len(values) != _SLOT_LENGTH:
            return default
        return (values[start], values[start + 1])

    @staticmethod
    def _start(axis: int) -> int:
        return 0 if axis == implot.ImAxis_.x1 else 2

    @staticmethod
    def _same(a: AxisRange, b: AxisRange) -> bool:
        lo_same = math.isclose(a[0], b[0], rel_tol=1e-6, abs_tol=1e-9)
        hi_same = math.isclose(a[1], b[1], rel_tol=1e-6, abs_tol=1e-9)
        return lo_same and hi_same

    @staticmethod
    def _is_range(value: AxisRange) -> bool:
        lo, hi = value
        return math.isfinite(lo) and math.isfinite(hi) and lo < hi
