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
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import implot

from punt_lux.display.renderers.imgui.range_slot import AxisRange, RangeSlot
from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.plot import PlotElement

__all__ = ["PlotViewport"]

_X_START = 0
_Y_START = 2


@final
class PlotViewport:
    """Read and write one plot's painted and configured ``x`` and ``y`` ranges."""

    _painted: RangeSlot
    _configured: RangeSlot
    __slots__ = ("_configured", "_painted")

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._painted = RangeSlot(
            state, f"{element_id}{WidgetState.PLOT_VIEWPORT_SUFFIX}"
        )
        self._configured = RangeSlot(
            state, f"{element_id}{WidgetState.PLOT_CONFIGURED_SUFFIX}"
        )
        return self

    @classmethod
    def for_plot(cls, state: WidgetState, elem: PlotElement) -> Self:
        """Return the viewport of ``elem``.

        An anonymous plot gets a private scratch state: its push id changes with
        every push, so ImPlot treats each push as a new plot and there is no view
        to remember, and a key in the scene's state would only leak.
        """
        return cls(state, elem.id) if elem.id else cls(WidgetState(), "")

    def x_range(self, default: AxisRange) -> AxisRange:
        """Return the last painted x range, or ``default`` before the first paint."""
        return self._painted.read(_X_START, default)

    def y_range(self, default: AxisRange) -> AxisRange:
        """Return the last painted y range, or ``default`` before the first paint."""
        return self._painted.read(_Y_START, default)

    def range(self, axis: int, default: AxisRange) -> AxisRange:
        """Return the last painted range of ``axis``, or ``default``."""
        return self._painted.read(self._start(axis), default)

    def configure(self, *, x: AxisRange, y: AxisRange) -> None:
        """Record the limits the producer asked for on this frame."""
        self._configured.write(x, y)

    def restarts(self, axis: int, limits: AxisRange) -> bool:
        """Return whether new producer ``limits`` must reach ``axis``.

        They must when the producer changed them since the last frame and the
        viewer has not moved the view away from the old limits. A plot that never
        painted has not been moved either.
        """
        start = self._start(axis)
        old = self._configured.read(start, limits)
        if self._same(old, limits):
            return False
        return self._same(self._painted.read(start, old), old)

    def observe(self, elem: PlotElement) -> None:
        """Remember the range ImPlot just painted; a static plot never moves."""
        if elem.view.is_static:
            return
        live = implot.get_plot_limits()
        self.remember(x=(live.x.min, live.x.max), y=(live.y.min, live.y.max))

    def remember(self, *, x: AxisRange, y: AxisRange) -> None:
        """Store the ranges just painted; an axis not ``lo < hi`` keeps its last."""
        self._painted.write(x, y)

    @staticmethod
    def _start(axis: int) -> int:
        return _X_START if axis == implot.ImAxis_.x1 else _Y_START

    @staticmethod
    def _same(a: AxisRange, b: AxisRange) -> bool:
        lo_same = math.isclose(a[0], b[0], rel_tol=1e-6, abs_tol=1e-9)
        hi_same = math.isclose(a[1], b[1], rel_tol=1e-6, abs_tol=1e-9)
        return lo_same and hi_same
