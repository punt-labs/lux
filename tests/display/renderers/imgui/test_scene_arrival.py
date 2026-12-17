"""SceneArrival -- a scene is read once on arrival: plots audited, logs placed."""

from __future__ import annotations

from unittest.mock import patch

from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter
from punt_lux.display.renderers.imgui.plot_audit import PlotAudit
from punt_lux.display.renderers.imgui.scene_arrival import SceneArrival
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.text import TextElement


def _arrival() -> SceneArrival:
    return SceneArrival(PlotAudit(BarSeriesPlotter()))


def test_a_scene_places_its_logs() -> None:
    arrival = _arrival()
    last, first = LogElement(id="b"), LogElement(id="a")
    msg = SceneMessage(
        id="s",
        elements=[first, TextElement(id="t", content="x"), last],
        frame_id="s",
    )
    arrival.scene(msg)
    assert (arrival.log_room.fills(first), arrival.log_room.fills(last)) == (
        False,
        True,
    )


def test_a_scene_runs_the_plot_audit() -> None:
    msg = SceneMessage(id="s", elements=[], frame_id="s")
    with patch.object(PlotAudit, "scene") as audited:
        _arrival().scene(msg)
    audited.assert_called_once_with(msg)


def test_the_arrival_exposes_the_audit_it_was_built_with() -> None:
    audit = PlotAudit(BarSeriesPlotter())
    assert SceneArrival(audit).plots is audit
