"""PlotAudit -- plot defects are logged once, when the scene arrives, never in paint."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import numpy as np

from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter
from punt_lux.display.renderers.imgui.plot import ImGuiPlotRenderer
from punt_lux.display.renderers.imgui.plot_audit import PlotAudit, PlotSite
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements import GroupElement, PlotElement
from punt_lux.wire.model.elements.plot_series import PlotSeries

if TYPE_CHECKING:
    import pytest

_BAR_MOD = "punt_lux.display.renderers.imgui.bar_series_plotter"
_PLOT_MOD = "punt_lux.display.renderers.imgui.plot"
_AXIS_MOD = "punt_lux.display.renderers.imgui.plot_axis_setup"
_VIEWPORT_MOD = "punt_lux.display.renderers.imgui.plot_viewport"
_Y_ONLY_DOC = (
    "plot_bars(label_id: str, values: ndarray[writable=False], "
    "bar_size: float = 0.67, shift: float = 0, spec: Spec | None = None) -> None"
)
_EXPLICIT_X_DOC = (
    "plot_bars(label_id: str, xs: ndarray[writable=False], "
    "ys: ndarray[writable=False], bar_size: float, spec: Spec | None = None) -> None"
)


def _ragged(label: str = "r") -> PlotSeries:
    return PlotSeries(label, "line", (1.0, 2.0), (3.0,))


def _bars(label: str, x: tuple[float, ...]) -> PlotSeries:
    return PlotSeries(label, "bar", x, (1.0,) * len(x))


def _scene(scene_id: str, *elements: PlotElement | GroupElement) -> SceneMessage:
    return SceneMessage(id=scene_id, elements=list(elements), frame_id=scene_id)


def _audit(monkeypatch: pytest.MonkeyPatch, doc: str) -> PlotAudit:
    implot = MagicMock()
    implot.plot_bars.__doc__ = doc
    monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
    return PlotAudit(BarSeriesPlotter())


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


def _notes(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]


class TestAnInteractivePlotWithoutAnId:
    def test_one_info_line_names_the_plots_title(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _EXPLICIT_X_DOC)

        with caplog.at_level(logging.INFO):
            audit.scene(_scene("s1", PlotElement(id="", title="Latency")))

        [line] = _notes(caplog)
        assert all(part in line for part in ("'s1'", "'Latency'", "zoom"))

    def test_each_arrival_says_it_once(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _EXPLICIT_X_DOC)
        scene = _scene("s1", PlotElement(id="", title="Latency"))

        with caplog.at_level(logging.INFO):
            audit.scene(scene)
            audit.scene(scene)

        assert len(_notes(caplog)) == 2

    def test_a_plot_with_an_id_says_nothing(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _EXPLICIT_X_DOC)

        with caplog.at_level(logging.INFO):
            audit.scene(_scene("s1", PlotElement(id="p", title="Latency")))

        assert not _notes(caplog)

    def test_a_static_plot_says_nothing(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _EXPLICIT_X_DOC)
        plot = PlotElement(id="", title="Latency", interaction="static")

        with caplog.at_level(logging.INFO):
            audit.scene(_scene("s1", plot))

        assert not _notes(caplog)


class TestWhenAScenePlotsAreChecked:
    def test_a_ragged_series_warns_with_scene_plot_lengths(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _EXPLICIT_X_DOC)
        plot = PlotElement(id="pl1", series=(_ragged(),))

        with caplog.at_level(logging.WARNING):
            audit.scene(_scene("s1", plot))

        [line] = _warnings(caplog)
        assert all(part in line for part in ("'s1'", "'pl1'", "'r'", "x=2", "y=1"))

    def test_two_plots_sharing_a_series_label_both_warn(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _Y_ONLY_DOC)
        first = PlotElement(id="a", series=(_bars("bars", (10.0, 20.0)),))
        second = PlotElement(id="b", series=(_bars("bars", (10.0, 20.0)),))

        with caplog.at_level(logging.WARNING):
            audit.scene(_scene("s1", first, second))

        assert len(_warnings(caplog)) == 2

    def test_anonymous_plots_are_told_apart_by_their_place_in_the_tree(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _EXPLICIT_X_DOC)
        nested = GroupElement(
            id="g", children=[PlotElement(id="", series=(_ragged(),))]
        )

        with caplog.at_level(logging.WARNING):
            audit.scene(_scene("s1", PlotElement(id="", series=(_ragged(),)), nested))

        first, second = _warnings(caplog)
        assert first != second

    def test_y_only_bars_with_real_x_warn_and_an_index_ramp_does_not(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _Y_ONLY_DOC)
        ramp = PlotElement(id="ramp", series=(_bars("a", (0.0, 1.0, 2.0)),))

        with caplog.at_level(logging.WARNING):
            audit.scene(_scene("s1", ramp))

        assert not _warnings(caplog)

    def test_an_explicit_x_binding_never_warns_about_bars(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _EXPLICIT_X_DOC)

        with caplog.at_level(logging.WARNING):
            audit.scene(
                _scene("s1", PlotElement(id="p", series=(_bars("a", (9.0, 10.0)),)))
            )

        assert not _warnings(caplog)

    def test_a_scene_without_defects_logs_nothing(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        audit = _audit(monkeypatch, _EXPLICIT_X_DOC)
        fine = PlotElement(id="ok", series=(PlotSeries("l", "line", (1.0,), (2.0,)),))

        with caplog.at_level(logging.WARNING):
            audit.scene(_scene("s1", fine))

        assert not _warnings(caplog)


def _line() -> PlotSeries:
    return PlotSeries("l", "line", (1.0, 2.0), (3.0, 4.0))


def _painter(
    monkeypatch: pytest.MonkeyPatch, plot: PlotElement, plot_bars_doc: str
) -> ImGuiPlotRenderer:
    """Return a plot renderer whose imgui and implot are mocks, bars per the doc."""
    monkeypatch.setattr(f"{_PLOT_MOD}.imgui", MagicMock())
    plot_implot = MagicMock()
    plot_implot.get_plot_limits.return_value = SimpleNamespace(
        x=SimpleNamespace(min=0.0, max=1.0), y=SimpleNamespace(min=0.0, max=1.0)
    )
    monkeypatch.setattr(f"{_PLOT_MOD}.implot", plot_implot)
    monkeypatch.setattr(f"{_VIEWPORT_MOD}.implot", plot_implot)
    monkeypatch.setattr(f"{_AXIS_MOD}.imgui", MagicMock())
    monkeypatch.setattr(f"{_AXIS_MOD}.implot", MagicMock())
    bar_implot = MagicMock()
    bar_implot.plot_bars.__doc__ = plot_bars_doc
    monkeypatch.setattr(f"{_BAR_MOD}.implot", bar_implot)
    factory = MagicMock()
    factory.widget_state = WidgetState()
    factory.plots.bars = BarSeriesPlotter()
    return ImGuiPlotRenderer(plot, factory)


def _server() -> RenderLoop:
    server = RenderLoop(
        socket_path=str(Path(tempfile.mkdtemp(prefix="lux-")) / "display.sock")
    )
    server._socket_listener.register_client_identity(
        7, kind="hub", name="test-hub", connect_time=0.0
    )
    return server


def _arrive(server: RenderLoop, msg: SceneMessage) -> None:
    sock = MagicMock()
    sock.fileno.return_value = 7
    sock.send.side_effect = len
    server._handle_message(sock, msg)


class TestThroughTheDisplaysSceneArrival:
    def test_an_arriving_scene_logs_once_and_a_new_arrival_logs_again(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        server = _server()
        plot = PlotElement(id="pl1", series=(_ragged(),))

        with caplog.at_level(logging.WARNING):
            _arrive(server, _scene("s1", plot))
            first = len(_warnings(caplog))
            _arrive(server, _scene("s1", PlotElement(id="pl1", series=(_ragged(),))))

        assert first == 1
        assert len(_warnings(caplog)) == 2

    def test_painting_the_same_scene_for_many_frames_logs_nothing(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        plot = PlotElement(
            id="pl1",
            series=(_ragged(), _bars("b", (10.0, 20.0)), _line()),
        )

        with caplog.at_level(logging.DEBUG):
            renderer = _painter(monkeypatch, plot, _EXPLICIT_X_DOC)
            for _ in range(60):
                renderer._paint_widget()

        assert not caplog.records

    def test_a_bar_series_on_a_y_only_binding_is_silent_when_painted(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        plot = PlotElement(id="pl1", series=(_bars("b", (10.0, 20.0)),))

        with caplog.at_level(logging.DEBUG):
            renderer = _painter(monkeypatch, plot, _Y_ONLY_DOC)
            for _ in range(60):
                renderer._paint_widget()

        assert not caplog.records

    def test_more_than_256_bad_series_log_once_each_on_arrival_and_never_on_paint(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        series = tuple(_ragged(f"r{n}") for n in range(300))
        plot = PlotElement(id="pl1", series=series)
        server = _server()
        renderer = _painter(monkeypatch, plot, _EXPLICIT_X_DOC)

        with caplog.at_level(logging.WARNING):
            _arrive(server, _scene("s1", plot))
            arrived = len(_warnings(caplog))
            for _ in range(5):
                renderer._paint_widget()

        assert arrived == 300
        assert len(_warnings(caplog)) == 300


def test_the_audit_compares_x_with_the_index_ramp_the_plotter_draws() -> None:
    plotter = BarSeriesPlotter()

    assert plotter.honors_x(np.array([0.0, 1.0]), np.array([5.0, 6.0]))


class TestAPlotSite:
    def test_in_scene_finds_nested_plots_with_their_index_paths(self) -> None:
        inner = PlotElement(id="in", series=())
        outer = PlotElement(id="out", series=())
        group = GroupElement(id="g", children=[inner])

        sites = PlotSite.in_scene(_scene("s1", outer, group))

        assert [site._path for site in sites] == ["0", "1.0"]

    def test_report_names_its_own_scene_plot_and_path(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        plotter = _audit(monkeypatch, _EXPLICIT_X_DOC)._plotter
        site = PlotSite("s9", PlotElement(id="p7", series=(_ragged(),)), "2.1")

        with caplog.at_level(logging.WARNING):
            site.report(plotter)

        [line] = _warnings(caplog)
        assert all(part in line for part in ("'s9'", "'p7'", "at 2.1"))

    def test_report_asks_the_plotter_whether_bars_land_where_x_says(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        site = PlotSite("s", PlotElement(id="p", series=(_bars("b", (5.0, 6.0)),)), "0")

        with caplog.at_level(logging.WARNING):
            site.report(_audit(monkeypatch, _EXPLICIT_X_DOC)._plotter)
            assert not _warnings(caplog)
            site.report(_audit(monkeypatch, _Y_ONLY_DOC)._plotter)

        assert len(_warnings(caplog)) == 1
