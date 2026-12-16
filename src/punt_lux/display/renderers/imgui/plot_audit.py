"""PlotAudit -- say, once per arriving scene, which plots cannot be drawn as sent."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

import numpy as np

from punt_lux.display.renderers.imgui.anonymous_plot import AnonymousPlot
from punt_lux.wire.model.elements.plot import PlotElement
from punt_lux.wire.model.validation_walk import HasChildElements

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter
    from punt_lux.wire.model import SceneMessage
    from punt_lux.wire.model.elements.plot_series import PlotSeries

__all__ = ["PlotAudit", "PlotSite"]

logger = logging.getLogger(__name__)


@final
class PlotSite:
    """One plot at one place in one scene, and what is wrong with it.

    The place is the scene id plus the plot's index path through the element
    tree, so anonymous plots and plots that share a series label stay distinct.
    """

    _scene_id: str
    _plot: PlotElement
    _path: str
    __slots__ = ("_path", "_plot", "_scene_id")

    def __new__(cls, scene_id: str, plot: PlotElement, path: str) -> Self:
        self = super().__new__(cls)
        self._scene_id = scene_id
        self._plot = plot
        self._path = path
        return self

    def anonymous_entry(self, generation: int) -> AnonymousPlot | None:
        """Return this plot's entry for ``generation``, or ``None`` if it has an id."""
        if self._plot.id:
            return None
        return AnonymousPlot(self._plot, f"anon-{generation}-{self._path}")

    @classmethod
    def in_scene(cls, msg: SceneMessage) -> list[Self]:
        """Return every plot in ``msg``'s element trees, in tree order."""
        return cls._within(msg.id, msg.elements, "")

    @classmethod
    def _within(
        cls, scene_id: str, elements: Sequence[object], prefix: str
    ) -> list[Self]:
        found: list[Self] = []
        for index, element in enumerate(elements):
            path = f"{prefix}{index}"
            if isinstance(element, PlotElement):
                found.append(cls(scene_id, element, path))
            if isinstance(element, HasChildElements):
                found.extend(
                    cls._within(scene_id, element.child_elements(), f"{path}.")
                )
        return found

    def report(self, plotter: BarSeriesPlotter) -> None:
        """Log what is wrong with this plot: unusable series, a lost zoom."""
        self._note_anonymous()
        for index, series in enumerate(self._plot.series):
            if series.is_ragged:
                self._warn_ragged(index, series)
            elif series.series_type == "bar" and not plotter.honors_x(
                np.array(series.x, dtype=np.float64),
                np.array(series.y, dtype=np.float64),
            ):
                self._warn_misplaced(index, series)

    def _note_anonymous(self) -> None:
        """Say once, per arrival, that an interactive plot has no id to keep a zoom."""
        if self._plot.id or self._plot.view.is_static:
            return
        logger.info(
            "scene %r plot %r has no id, so the viewer's zoom is lost whenever "
            "the plot is updated; give an interactive plot an id",
            self._scene_id,
            self._plot.title,
        )

    def _warn_ragged(self, index: int, series: PlotSeries) -> None:
        logger.warning(
            "scene %r plot %r (at %s) series[%d] %r is ragged (x=%d, y=%d) and is "
            "skipped when drawn; the Hub validate gate should have rejected it",
            self._scene_id,
            self._plot.id,
            self._path,
            index,
            series.label,
            len(series.x),
            len(series.y),
        )

    def _warn_misplaced(self, index: int, series: PlotSeries) -> None:
        logger.warning(
            "scene %r plot %r (at %s) series[%d] %r has explicit x, but "
            "implot.plot_bars on this imgui-bundle build takes no x argument: its "
            "bars are drawn at indices 0..%d",
            self._scene_id,
            self._plot.id,
            self._path,
            index,
            series.label,
            len(series.y) - 1,
        )


@final
class PlotAudit:
    """Log what the Display will skip or misplace in a scene's plots.

    The check runs when the Display installs a scene it received, which is an
    event, and never while painting: the render path repaints every plot every
    frame, so a line logged there would repeat sixty times a second. A scene that
    arrives again is checked again. It asks the bar plotter it is given whether
    bars land where their x says, because the installed ``plot_bars`` signature
    decides what counts as a misplaced bar.
    """

    _plotter: BarSeriesPlotter
    __slots__ = ("_plotter",)

    def __new__(cls, plotter: BarSeriesPlotter) -> Self:
        self = super().__new__(cls)
        self._plotter = plotter
        return self

    def scene(self, msg: SceneMessage) -> None:
        """Log every plot defect in ``msg``'s element trees."""
        for site in PlotSite.in_scene(msg):
            site.report(self._plotter)
