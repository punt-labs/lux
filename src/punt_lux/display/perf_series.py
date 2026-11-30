"""FpsSeries -- the frames counted in each whole second, ready for a bar chart."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self

import numpy as np

if TYPE_CHECKING:
    from numpy.typing import NDArray

__all__ = ["FpsSeries"]


@dataclass(frozen=True, slots=True, eq=False)
class FpsSeries:
    """Frames per second for each whole second of the window, oldest first.

    An immutable value built once per refresh by :meth:`of`, so drawing a frame
    only reads the arrays. ``x_data`` counts seconds ago (-1 is the latest) and
    ``y_data`` is the frames of each second, both ``float64`` as ImPlot takes
    them. ``y_max`` is the top of the fps axis, which always starts at 0.
    """

    # The tallest bar leaves a tenth of the plot above it, so a peak is not
    # clipped by the frame of the chart.
    HEADROOM: ClassVar[float] = 1.15

    x_data: NDArray[np.float64]
    y_data: NDArray[np.float64]
    y_max: float

    @classmethod
    def of(cls, frames_per_second: tuple[int, ...]) -> Self:
        """Build the series for the frames counted in each whole second."""
        y_data = np.array(frames_per_second, dtype=np.float64)
        peak = max(float(y_data.max(initial=0.0)), 1.0)
        return cls(
            x_data=np.arange(-len(y_data), 0, dtype=np.float64),
            y_data=y_data,
            y_max=peak * cls.HEADROOM,
        )

    def __len__(self) -> int:
        return len(self.y_data)

    def x_limits(self, *, positioned: bool) -> tuple[float, float]:
        """Return the x axis span: the seconds, or the bar indices if unpositioned.

        A ``plot_bars`` binding with no x argument puts bar *i* at x = *i*, so the
        seconds-ago span would leave every bar outside the plot.
        """
        if positioned:
            return (float(self.x_data[0]) - 1.0, 0.0)
        return (-0.5, len(self) - 0.5)
