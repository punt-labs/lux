"""FrameTurn -- the steps of each frame, in order, and the swap flush."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import Mock

import pytest

from punt_lux.display.display_log import DisplayLog
from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.frame_timing import FrameTiming
from punt_lux.display.frame_turn import FrameTurn
from punt_lux.display.paint_clock import PaintClock
from punt_lux.display.query_dispatcher import QueryRouter
from punt_lux.display.replica import SceneReplica
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.stall_log import StallLog

if TYPE_CHECKING:
    from punt_lux.display.client_queries import ClientQueries


class _Recorder:
    """One double for every collaborator: records the order calls arrive in."""

    calls: list[str]

    def __init__(self) -> None:
        self.calls = []

    def swapped(self) -> tuple[float, ...]:
        self.calls.append("swapped")
        return ()

    def before_swap(self) -> None:
        self.calls.append("capture")


def _turn(
    rec: _Recorder, *, clock: bool = False, meter: FrameMeter | None = None
) -> FrameTurn:
    return FrameTurn(
        queries=cast("ClientQueries", rec),
        timing=FrameTiming(
            paint_clock=cast("PaintClock", rec) if clock else PaintClock(),
            meter=meter
            or FrameMeter(idle_interval_ms=lambda: 33.3, is_idling=lambda: False),
            stalls=StallLog.standard(),
        ),
    )


class TestTheFramesSteps:
    def test_the_steps_run_in_the_order_given(self) -> None:
        calls: list[str] = []

        FrameTurn.run(
            lambda: calls.append("apply"),
            lambda: calls.append("draw"),
            lambda: calls.append("flush"),
        )

        assert calls == ["apply", "draw", "flush"]

    def test_a_step_that_raises_ends_the_turn_and_the_error_surfaces(self) -> None:
        calls: list[str] = []

        def broken() -> None:
            raise RuntimeError("a frame that cannot draw")

        with pytest.raises(RuntimeError, match="cannot draw"):
            FrameTurn.run(broken, lambda: calls.append("never"))

        assert calls == []


class TestWhatASwapReleases:
    def test_the_swap_is_timed_and_nothing_else_happens(self) -> None:
        rec = _Recorder()

        _turn(rec, clock=True).after_swap()

        assert rec.calls == ["swapped"]

    def test_the_capture_is_taken_before_the_swap(self) -> None:
        # The back buffer holds the drawn frame only until the swap; a front-buffer
        # read after it is blank on Mesa/GLX. So the pixels are read before the
        # swap, and the connection side writes them on its own.
        rec = _Recorder()
        turn = _turn(rec, clock=True)

        turn.before_swap()
        turn.after_swap()

        assert rec.calls == ["capture", "swapped"]


class TestTheFrameMeter:
    def test_each_swap_is_one_frame_for_the_meter(self) -> None:
        ticks = iter((1.0, 1.016, 1.033, 1.050))
        meter = FrameMeter(
            clock=lambda: next(ticks),
            idle_interval_ms=lambda: 33.3,
            is_idling=lambda: False,
        )
        turn = _turn(_Recorder(), meter=meter)

        turn.after_swap()
        turn.after_swap()
        turn.after_swap()

        # The fourth reading is the report's own "now".
        assert meter.summary().frames == 2


class TestTheFrameTimeline:
    def test_a_scene_received_and_painted_is_timed_at_the_swap(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        rec = _Recorder()
        turn = _turn(rec)

        record = Mock()
        monkeypatch.setattr(
            "punt_lux.display.paint_telemetry.record_first_paint", record
        )
        turn.scene_received("s1")
        turn.scene_painted("s1")
        turn.after_swap()

        record.assert_called_once()


class TestTheStandardTurn:
    def test_it_takes_its_turn_with_the_displays_own_frame_timing(self) -> None:
        rec = _Recorder()
        turn = FrameTurn.standard(
            queries=cast("ClientQueries", rec),
            router=cast("QueryRouter", Mock()),
            meter=FrameMeter.standard(),
        )

        assert isinstance(turn._timing, FrameTiming)  # test seam: built inside

    def test_it_registers_the_frame_meters_readout_with_the_router(self) -> None:
        router = QueryRouter(
            SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _i: None),
            DisplayLog(),
            lambda _key: 1,
        )
        meter = FrameMeter.standard()

        FrameTurn.standard(
            queries=cast("ClientQueries", _Recorder()), router=router, meter=meter
        )

        resp = router.handle_query("frame_perf", {})
        assert (resp.error, resp.result) == (None, meter.summary().to_payload())
