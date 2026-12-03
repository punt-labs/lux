"""BarSeriesPlotter -- draw ImPlot bars through whichever signature is installed."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

import numpy as np
from imgui_bundle import implot

from punt_lux.display.renderers.imgui.warn_once import WarnOnce

if TYPE_CHECKING:
    from numpy.typing import NDArray

__all__ = ["BarSeriesPlotter"]

logger = logging.getLogger(__name__)


@final
class BarSeriesPlotter:
    """Draw bar series, dispatching on the declared ``implot.plot_bars`` signature.

    imgui-bundle ships two plot_bars forms: explicit-x ``(label, xs, ys, bar_size)``
    and y-only ``(label, values, bar_size)``. Which is available is read once from
    the binding's own declared signature — *not* probed by catching a ``TypeError``,
    so a genuine ``TypeError`` (bad arrays) propagates on every call including the
    first instead of being masked into a silent y-only mis-render. On a y-only
    build, explicit x cannot be honored: a series carrying non-index x renders at
    0..n-1, so warn once per plot rather than silently mispositioning the bars.

    Construction reads the binding, so a binding that cannot be read fails when the
    Display builds its plotters, not on the first bar painted.
    """

    _takes_x: bool
    _warned: WarnOnce
    _ramp: NDArray[np.float64]  # read-only 0..n-1 comparison ramp; grows, never shrinks
    __slots__ = ("_ramp", "_takes_x", "_warned")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._takes_x = cls._binding_takes_explicit_x()
        self._warned = WarnOnce()
        self._ramp = self._read_only_ramp(0)
        return self

    @property
    def takes_explicit_x(self) -> bool:
        """Return whether bars land at the x positions the caller gives."""
        return self._takes_x

    @staticmethod
    def _binding_takes_explicit_x() -> bool:
        """Return whether the installed plot_bars declares an explicit-x overload.

        Reads ``implot.plot_bars.__doc__`` (``inspect.signature`` raises on the
        nanobind binding). An explicit-x overload declares two leading array
        parameters (``xs``, ``ys``) before ``bar_size``; the y-only overload
        declares one (``values``). Raises ``RuntimeError`` if the binding declares
        no parseable signature — a build problem to surface, not to guess around.
        """
        doc = implot.plot_bars.__doc__ or ""
        overloads = [
            ln for ln in doc.splitlines() if ln.lstrip().startswith("plot_bars(")
        ]
        if not overloads:
            msg = "cannot read implot.plot_bars signature from the installed binding"
            raise RuntimeError(msg)
        count = BarSeriesPlotter._leading_array_count
        return any(count(line) >= 2 for line in overloads)

    @staticmethod
    def _leading_array_count(signature: str) -> int:
        """Count the leading ``ndarray`` params after ``label_id`` in one overload."""
        params = signature[signature.index("(") + 1 : signature.rindex(")")].split(",")
        count = 0
        for param in params[1:]:  # skip label_id
            if "ndarray" not in param:
                break
            count += 1
        return count

    def plot(
        self, label: str, x_data: NDArray[np.float64], y_data: NDArray[np.float64]
    ) -> None:
        """Draw one bar series, honoring explicit x where the binding supports it."""
        if self._takes_x:
            implot.plot_bars(label, x_data, y_data, 0.67)
        else:
            self._plot_y_only(label, x_data, y_data)

    def _plot_y_only(
        self, label: str, x_data: NDArray[np.float64], y_data: NDArray[np.float64]
    ) -> None:
        """Draw with the y-only signature, warning once per plot if x was positions."""
        if label not in self._warned and not self._is_index_ramp(x_data, y_data):
            self._warned.first(label)
            logger.warning(
                "implot.plot_bars on this imgui-bundle build takes no x argument; "
                "bar series %r with explicit x renders at indices 0..%d",
                label,
                len(y_data) - 1,
            )
        implot.plot_bars(label, y_data, 0.67)

    @staticmethod
    def _read_only_ramp(n: int) -> NDArray[np.float64]:
        """Return the 0..n-1 ramp as a read-only array."""
        ramp = np.arange(n, dtype=np.float64)
        ramp.setflags(write=False)
        return ramp

    def _is_index_ramp(
        self, x_data: NDArray[np.float64], y_data: NDArray[np.float64]
    ) -> bool:
        """Return whether x is the trivial 0..n-1 ramp the y-only form implies.

        The ramp is reused: it is rebuilt only when a longer series arrives, and
        shorter series compare against a view of its prefix. Each call still makes
        that view and the comparison's temporary boolean array.
        """
        n = len(y_data)
        if len(self._ramp) < n:
            self._ramp = self._read_only_ramp(n)
        return bool(np.array_equal(x_data, self._ramp[:n]))
