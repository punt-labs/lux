"""PlotViewport keeps a plot's last painted axis ranges in the scene's widget state."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from imgui_bundle import implot

from punt_lux.display.renderers.imgui.plot_viewport import PlotViewport
from punt_lux.display.replica import SceneReplica
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements import PlotElement, TextElement

if TYPE_CHECKING:
    import pytest

    from punt_lux.wire.model.elements import Element

_X = (0.0, 10.0)
_Y = (-1.0, 5.0)
_VIEWPORT_MOD = "punt_lux.display.renderers.imgui.plot_viewport"


def _viewport(state: WidgetState, element_id: str = "p") -> PlotViewport:
    return PlotViewport(state, element_id)


def _live(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Patch ImPlot so the live plot reports x 0..3 and y 1..2."""
    fake = MagicMock()
    fake.get_plot_limits.return_value = SimpleNamespace(
        x=SimpleNamespace(min=0.0, max=3.0), y=SimpleNamespace(min=1.0, max=2.0)
    )
    monkeypatch.setattr(f"{_VIEWPORT_MOD}.implot", fake)
    return fake


class TestCapture:
    def test_an_interactive_plot_remembers_the_live_limits(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _live(monkeypatch)
        state = WidgetState()
        elem = PlotElement(id="p")
        PlotViewport.for_plot(state, elem).observe(elem)
        assert _viewport(state).y_range(_Y) == (1.0, 2.0)

    def test_a_static_plot_never_reads_the_live_limits(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = _live(monkeypatch)
        state = WidgetState()
        elem = PlotElement(id="p", interaction="static")
        PlotViewport.for_plot(state, elem).observe(elem)
        fake.get_plot_limits.assert_not_called()

    def test_an_anonymous_plot_remembers_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _live(monkeypatch)
        state = WidgetState()
        elem = PlotElement(id="")
        viewport = PlotViewport.for_plot(state, elem)
        viewport.configure(x=_X, y=_Y)
        viewport.observe(elem)
        assert state.observable_snapshot() == {}

    def test_an_anonymous_plot_starts_every_frame_with_no_memory(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _live(monkeypatch)
        state = WidgetState()
        elem = PlotElement(id="")
        first = PlotViewport.for_plot(state, elem)
        first.configure(x=_X, y=_Y)
        first.observe(elem)
        next_frame = PlotViewport.for_plot(state, elem)
        assert not next_frame.restarts(_Y1, (-1.0, 9.0))
        assert next_frame.y_range(_Y) == _Y


_Y1 = implot.ImAxis_.y1


def _scene(*, plot: bool = True) -> SceneMessage:
    """Return scene ``s1`` holding the plot ``p`` and a text element."""
    elements: list[Element] = [TextElement(id="t", content="x")]
    if plot:
        elements.append(PlotElement(id="p"))
    return SceneMessage(id="s1", elements=elements, frame_id="s1")


class TestRestarts:
    """A producer's new limits reach a view the viewer has not moved."""

    @staticmethod
    def _painted(state: WidgetState) -> PlotViewport:
        viewport = _viewport(state)
        viewport.configure(x=_X, y=_Y)
        viewport.remember(x=_X, y=_Y)
        return viewport

    def test_new_limits_restart_a_view_still_at_the_old_limits(self) -> None:
        viewport = self._painted(WidgetState())
        assert viewport.restarts(_Y1, (-1.0, 9.0))

    def test_new_limits_leave_a_view_the_viewer_has_zoomed(self) -> None:
        viewport = self._painted(WidgetState())
        viewport.remember(x=_X, y=(0.0, 1.0))
        assert not viewport.restarts(_Y1, (-1.0, 9.0))

    def test_unchanged_limits_never_restart(self) -> None:
        viewport = self._painted(WidgetState())
        assert not viewport.restarts(_Y1, _Y)

    def test_the_first_limits_never_restart(self) -> None:
        assert not _viewport(WidgetState()).restarts(_Y1, _Y)

    def test_new_limits_restart_a_plot_that_never_painted(self) -> None:
        viewport = _viewport(WidgetState())
        viewport.configure(x=_X, y=_Y)
        assert viewport.restarts(_Y1, (-1.0, 9.0))


class TestThroughARePush:
    """The slots cross the real re-push path a producer's update takes."""

    @staticmethod
    def _replica() -> tuple[SceneReplica, PlotViewport]:
        replica = SceneReplica(
            popups=PopupLedger(), on_scene_replaced=lambda _ids: None
        )
        replica.handle_framed_scene(_scene(), owner_fd=10)
        state = replica.widget_state_for("s1")
        assert state is not None
        return replica, _viewport(state)

    def test_new_limits_restart_an_unmoved_view_after_a_re_push(self) -> None:
        replica, viewport = self._replica()
        viewport.configure(x=_X, y=_Y)
        viewport.remember(x=_X, y=_Y)
        replica.handle_framed_scene(_scene(), owner_fd=10)
        assert viewport.restarts(_Y1, (-1.0, 9.0))

    def test_a_viewers_zoom_survives_a_re_push(self) -> None:
        replica, viewport = self._replica()
        viewport.configure(x=_X, y=_Y)
        viewport.remember(x=_X, y=(0.0, 1.0))
        replica.handle_framed_scene(_scene(), owner_fd=10)
        assert viewport.y_range(_Y) == (0.0, 1.0)

    def test_a_plot_the_re_push_drops_loses_both_slots(self) -> None:
        replica, viewport = self._replica()
        viewport.configure(x=_X, y=_Y)
        viewport.remember(x=_X, y=_Y)
        replica.handle_framed_scene(_scene(plot=False), owner_fd=10)
        assert not viewport.restarts(_Y1, (-1.0, 9.0))
        assert viewport.y_range(_Y) == _Y


class TestPlotViewport:
    def test_an_unpainted_plot_reports_the_defaults(self) -> None:
        viewport = _viewport(WidgetState())
        assert (viewport.x_range(_X), viewport.y_range(_Y)) == (_X, _Y)

    def test_the_remembered_ranges_replace_the_defaults(self) -> None:
        viewport = _viewport(WidgetState())
        viewport.remember(x=(2.0, 4.0), y=(0.5, 1.5))
        assert (viewport.x_range(_X), viewport.y_range(_Y)) == (
            (2.0, 4.0),
            (0.5, 1.5),
        )

    def test_a_second_plot_does_not_see_the_first_plots_ranges(self) -> None:
        state = WidgetState()
        _viewport(state, "a").remember(x=(2.0, 4.0), y=(0.5, 1.5))
        assert _viewport(state, "b").x_range(_X) == _X

    def test_a_non_finite_range_is_not_remembered(self) -> None:
        viewport = _viewport(WidgetState())
        viewport.remember(x=(0.0, math.nan), y=(0.5, 1.5))
        assert viewport.x_range(_X) == _X

    def test_one_bad_axis_does_not_block_the_other_being_remembered(self) -> None:
        viewport = _viewport(WidgetState())
        viewport.remember(x=(0.0, math.nan), y=(0.5, 1.5))
        assert viewport.y_range(_Y) == (0.5, 1.5)

    def test_one_bad_axis_does_not_block_the_other_being_configured(self) -> None:
        viewport = _viewport(WidgetState())
        viewport.configure(x=(3.0, 3.0), y=_Y)
        assert viewport.restarts(_Y1, (-1.0, 9.0))

    def test_a_range_whose_span_overflows_is_not_remembered(self) -> None:
        viewport = _viewport(WidgetState())
        viewport.remember(x=_X, y=(-1e308, 1e308))
        assert viewport.y_range(_Y) == _Y

    def test_an_inverted_range_is_not_remembered(self) -> None:
        viewport = _viewport(WidgetState())
        viewport.remember(x=(4.0, 2.0), y=(0.5, 1.5))
        assert viewport.x_range(_X) == _X

    def test_a_corrupted_slot_reports_the_defaults(self) -> None:
        state = WidgetState()
        state.set(f"p{WidgetState.PLOT_VIEWPORT_SUFFIX}", "garbage")
        assert _viewport(state).x_range(_X) == _X

    def test_a_removed_plot_forgets_the_ranges(self) -> None:
        state = WidgetState()
        viewport = _viewport(state)
        viewport.remember(x=(2.0, 4.0), y=(0.5, 1.5))
        state.discard_for("p")
        assert viewport.x_range(_X) == _X
