"""PlotSupport — what the Display keeps about plots beyond a single frame."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers.imgui.anonymous_plots import AnonymousPlots
from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter
from punt_lux.display.renderers.imgui.plot_audit import PlotAudit

if TYPE_CHECKING:
    from punt_lux.wire.model import SceneMessage

__all__ = ["PlotSupport"]


@final
class PlotSupport:
    """Own the bar plotter, the arrival audit and the anonymous-plot registry.

    Built with the renderer factory at Display startup, so a binding whose bar
    signature cannot be read fails there rather than on the first bar plot
    painted. A scene's arrival reaches the audit and the registry together, once;
    painting reads the plotter and the registry and never logs.
    """

    _bars: BarSeriesPlotter
    _audit: PlotAudit
    _anonymous: AnonymousPlots
    __slots__ = ("_anonymous", "_audit", "_bars")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._bars = BarSeriesPlotter()
        self._audit = PlotAudit(self._bars)
        self._anonymous = AnonymousPlots()
        return self

    @property
    def bars(self) -> BarSeriesPlotter:
        """Return the plotter every bar series in a plot is drawn through."""
        return self._bars

    @property
    def anonymous(self) -> AnonymousPlots:
        """Return the keys and memory of the plots that carry no id."""
        return self._anonymous

    def arrive(self, msg: SceneMessage) -> None:
        """Audit the plots of an arriving scene and enrol its id-less ones."""
        self._audit.scene(msg)
        self._anonymous.arrive(msg)
