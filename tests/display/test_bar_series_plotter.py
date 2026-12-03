"""BarSeriesPlotter -- bars through whichever plot_bars signature is installed."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import numpy as np
import pytest

from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter

_BAR_MOD = "punt_lux.display.renderers.imgui.bar_series_plotter"

# The two plot_bars overloads imgui-bundle declares, as their doc-line signatures.
_EXPLICIT_X_DOC = (
    "plot_bars(label_id: str, xs: ndarray[writable=False], "
    "ys: ndarray[writable=False], bar_size: float, spec: Spec | None = None) -> None"
)
_Y_ONLY_DOC = (
    "plot_bars(label_id: str, values: ndarray[writable=False], "
    "bar_size: float = 0.67, shift: float = 0, spec: Spec | None = None) -> None"
)


def _implot_with_signature(doc: str) -> MagicMock:
    """A fake implot whose plot_bars declares the given signature and counts calls."""
    implot = MagicMock()
    implot.plot_bars.__doc__ = doc
    return implot


class TestBarSignatureProbe:
    def test_explicit_x_binding_keeps_x_and_stays_silent(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        implot = _implot_with_signature(_EXPLICIT_X_DOC)
        monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
        plotter = BarSeriesPlotter()
        with caplog.at_level(logging.WARNING):
            plotter.plot("bars", np.array([10.0, 20.0]), np.array([1.0, 2.0]))
        assert not caplog.records
        assert len(implot.plot_bars.call_args_list[-1].args) == 4  # label, xs, ys, size

    def test_genuine_typeerror_propagates_on_the_first_series(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        implot = _implot_with_signature(_EXPLICIT_X_DOC)
        implot.plot_bars.side_effect = TypeError("genuine array error")
        monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
        plotter = BarSeriesPlotter()
        with pytest.raises(TypeError, match="genuine array error"):
            plotter.plot("bad", np.array([1.0]), np.array([2.0]))

    def test_y_only_binding_warns_once_per_plot_on_non_index_x(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        implot = _implot_with_signature(_Y_ONLY_DOC)
        monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
        plotter = BarSeriesPlotter()
        x = np.array([10.0, 20.0, 30.0])
        y = np.array([1.0, 2.0, 3.0])
        with caplog.at_level(logging.WARNING):
            plotter.plot("first", x, y)
            plotter.plot("first", x, y)
            plotter.plot("second", x, y)
            plotter.plot("second", x, y)
        warnings = [r for r in caplog.records if "takes no x argument" in r.message]
        assert len(warnings) == 2  # one per plot, not one per process
        assert len(implot.plot_bars.call_args_list[-1].args) == 3  # label, values, size

    def test_y_only_binding_is_silent_on_index_ramp(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        implot = _implot_with_signature(_Y_ONLY_DOC)
        monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
        plotter = BarSeriesPlotter()
        with caplog.at_level(logging.WARNING):
            plotter.plot("ramp", np.array([0.0, 1.0, 2.0]), np.array([5.0, 6.0, 7.0]))
        assert not caplog.records  # y-only faithfully renders an index ramp

    def test_unparseable_signature_fails_loud(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        implot = _implot_with_signature("no signature here")
        monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
        with pytest.raises(RuntimeError, match="cannot read implot"):
            BarSeriesPlotter()


class _ArangeSpy:
    """Stands in for ``numpy`` in the plotter module, counting ramp builds."""

    float64 = np.float64
    array_equal = staticmethod(np.array_equal)

    def __init__(self) -> None:
        self.calls = 0

    def arange(self, *args: object, **kwargs: object) -> object:
        self.calls += 1
        return np.arange(*args, **kwargs)  # type: ignore[call-overload]


class TestNoAllocationPerFrame:
    def _plotter(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> tuple[BarSeriesPlotter, _ArangeSpy]:
        monkeypatch.setattr(f"{_BAR_MOD}.implot", _implot_with_signature(_Y_ONLY_DOC))
        spy = _ArangeSpy()
        plotter = BarSeriesPlotter()
        monkeypatch.setattr(f"{_BAR_MOD}.np", spy)
        spy.calls = 0
        return plotter, spy

    def test_repeated_index_plots_of_one_length_build_the_ramp_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plotter, spy = self._plotter(monkeypatch)
        x = np.array([0.0, 1.0, 2.0])
        y = np.array([5.0, 6.0, 7.0])

        for _ in range(5):
            plotter.plot("ramp", x, y)

        assert spy.calls == 1

    def test_a_new_length_builds_a_new_ramp(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plotter, spy = self._plotter(monkeypatch)

        plotter.plot("a", np.array([0.0, 1.0]), np.array([1.0, 2.0]))
        plotter.plot("b", np.array([0.0, 1.0, 2.0]), np.array([1.0, 2.0, 3.0]))

        assert spy.calls == 2

    def test_after_the_warning_has_fired_no_ramp_is_built(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plotter, spy = self._plotter(monkeypatch)
        x = np.array([10.0, 20.0])
        y = np.array([1.0, 2.0])
        plotter.plot("first", x, y)
        built = spy.calls

        for _ in range(5):
            plotter.plot("again", x, y)

        assert spy.calls == built

    def test_alternating_lengths_build_the_ramp_at_most_twice(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        implot = _implot_with_signature(_Y_ONLY_DOC)
        monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
        spy = _ArangeSpy()
        plotter = BarSeriesPlotter()
        monkeypatch.setattr(f"{_BAR_MOD}.np", spy)
        spy.calls = 0
        short_x, short_y = np.array([0.0, 1.0]), np.array([4.0, 5.0])
        long_x, long_y = np.array([0.0, 1.0, 2.0]), np.array([6.0, 7.0, 8.0])

        with caplog.at_level(logging.WARNING):
            for _ in range(4):
                for x, y in ((short_x, short_y), (long_x, long_y)):
                    plotter.plot("bars", x, y)
                    sent = implot.plot_bars.call_args_list[-1].args
                    assert sent[0] == "bars"
                    assert np.array_equal(sent[1], y)

        assert not caplog.records
        assert spy.calls <= 2


def test_the_renderer_factory_reads_the_binding_when_the_display_builds_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory

    monkeypatch.setattr(
        f"{_BAR_MOD}.implot", _implot_with_signature("no signature here")
    )

    with pytest.raises(RuntimeError, match="cannot read implot"):
        ImGuiRendererFactory(
            widget_state=MagicMock(), texture_cache=MagicMock(), emit=MagicMock()
        )


def test_a_plot_that_first_drew_at_indices_still_warns_when_it_later_uses_real_x(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(f"{_BAR_MOD}.implot", _implot_with_signature(_Y_ONLY_DOC))
    plotter = BarSeriesPlotter()
    y = np.array([1.0, 2.0])

    with caplog.at_level(logging.WARNING):
        plotter.plot("bars", np.array([0.0, 1.0]), y)
        plotter.plot("bars", np.array([10.0, 20.0]), y)

    assert len([r for r in caplog.records if "takes no x argument" in r.message]) == 1
