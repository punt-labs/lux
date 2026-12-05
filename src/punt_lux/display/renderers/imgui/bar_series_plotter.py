"""BarSeriesPlotter -- draw ImPlot bars through whichever signature is installed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

import numpy as np
from imgui_bundle import implot

if TYPE_CHECKING:
    from numpy.typing import NDArray

__all__ = ["BarSeriesPlotter"]


@final
class BarSeriesPlotter:
    """Draw bar series, dispatching on the declared ``implot.plot_bars`` signature.

    imgui-bundle ships two plot_bars forms: explicit-x ``(label, xs, ys, bar_size)``
    and y-only ``(label, values, bar_size)``. Which is available is read once from
    the binding's own declared signature — *not* probed by catching a ``TypeError``,
    so a genuine ``TypeError`` (bad arrays) propagates on every call including the
    first instead of being masked into a silent y-only mis-render. On a y-only
    build, explicit x cannot be honored: :meth:`honors_x` tells the caller so, and
    drawing itself never logs.

    Construction reads the binding, so a binding that cannot be read fails when the
    Display builds its plotters, not on the first bar painted.
    """

    _takes_x: bool
    __slots__ = ("_takes_x",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._takes_x = cls._binding_takes_explicit_x()
        return self

    @property
    def takes_explicit_x(self) -> bool:
        """Return whether bars land at the x positions the caller gives."""
        return self._takes_x

    def honors_x(
        self, x_data: NDArray[np.float64], y_data: NDArray[np.float64]
    ) -> bool:
        """Return whether bars drawn from these arrays land at the x they carry.

        True on an explicit-x binding; on a y-only binding only when x is already
        the 0..n-1 index ramp, which is where y-only bars are drawn.
        """
        return self._takes_x or bool(
            np.array_equal(x_data, np.arange(len(y_data), dtype=np.float64))
        )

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
            implot.plot_bars(label, y_data, 0.67)
