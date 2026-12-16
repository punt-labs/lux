"""BarSeriesPlotter -- bars through whichever plot_bars signature is installed."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import numpy as np
import pytest

from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter
from punt_lux.display.replica.popup_ledger import PopupLedger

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

    def test_y_only_binding_draws_values_without_logging(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        implot = _implot_with_signature(_Y_ONLY_DOC)
        monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
        plotter = BarSeriesPlotter()
        x = np.array([10.0, 20.0, 30.0])
        y = np.array([1.0, 2.0, 3.0])
        with caplog.at_level(logging.DEBUG):
            for _ in range(3):
                plotter.plot("bars", x, y)
        assert not caplog.records  # drawing never logs
        assert len(implot.plot_bars.call_args_list[-1].args) == 3  # label, values, size

    def test_unparseable_signature_fails_loud(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        implot = _implot_with_signature("no signature here")
        monkeypatch.setattr(f"{_BAR_MOD}.implot", implot)
        with pytest.raises(RuntimeError, match="cannot read implot"):
            BarSeriesPlotter()


class TestHonorsX:
    def test_an_explicit_x_binding_honors_any_x(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            f"{_BAR_MOD}.implot", _implot_with_signature(_EXPLICIT_X_DOC)
        )

        assert BarSeriesPlotter().honors_x(np.array([10.0, 20.0]), np.array([1.0, 2.0]))

    def test_a_y_only_binding_honors_only_the_index_ramp(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(f"{_BAR_MOD}.implot", _implot_with_signature(_Y_ONLY_DOC))
        plotter = BarSeriesPlotter()
        y = np.array([1.0, 2.0])

        assert plotter.honors_x(np.array([0.0, 1.0]), y)
        assert not plotter.honors_x(np.array([10.0, 20.0]), y)


def test_the_renderer_factory_reads_the_binding_when_the_display_builds_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory

    monkeypatch.setattr(
        f"{_BAR_MOD}.implot", _implot_with_signature("no signature here")
    )

    with pytest.raises(RuntimeError, match="cannot read implot"):
        ImGuiRendererFactory(
            widget_state=MagicMock(),
            popups=PopupLedger(),
            texture_cache=MagicMock(),
            emit=MagicMock(),
            markdown_links=MarkdownLinks.detached(),
        )
