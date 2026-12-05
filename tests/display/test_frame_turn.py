"""FrameTurn -- the sockets' turn each frame, under one deadline, and the swap flush."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import Mock

import pytest

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.frame_timing import FrameTiming
from punt_lux.display.frame_turn import FrameTurn
from punt_lux.display.paint_clock import PaintClock

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.client_queries import ClientQueries
    from punt_lux.display.client_sender import ClientSender
    from punt_lux.display.cross_host_pump import CrossHostPump
    from punt_lux.display.socket_server import SocketListener


class _Recorder:
    """One double for every collaborator: records the order calls arrive in."""

    calls: list[str]
    _frame_perf: Callable[[], dict[str, object]]

    def __init__(self) -> None:
        self.calls = []

    def accept_connections(self) -> None:
        self.calls.append("accept")

    def poll_clients(self) -> None:
        self.calls.append("poll")

    def promote_connection(self, _sock: object) -> None:
        self.calls.append("promote")

    def set_frame_deadline(self, _deadline: float) -> None:
        self.calls.append("deadline-set")

    def clear_frame_deadline(self) -> None:
        self.calls.append("deadline-clear")

    def serve_frame_perf(self, report: Callable[[], dict[str, object]]) -> None:
        self.calls.append("serve-frame-perf")
        self._frame_perf = report

    def frame_perf(self) -> dict[str, object]:
        return self._frame_perf()

    def release_acks(self) -> None:
        self.calls.append("release-acks")

    def swapped(self) -> tuple[float, ...]:
        self.calls.append("swapped")
        return ()

    def before_swap(self) -> None:
        self.calls.append("capture")

    def after_swap(self) -> None:
        self.calls.append("screenshot")

    def accept_pending(self) -> None:
        self.calls.append("accept-pending")

    def pump_ready(self) -> list[object]:
        return []

    def shutdown(self) -> None:
        self.calls.append("shutdown")


def _turn(
    rec: _Recorder,
    *,
    cross_host: bool = False,
    clock: bool = False,
    meter: FrameMeter | None = None,
) -> FrameTurn:
    return FrameTurn(
        sockets=cast("SocketListener", rec),
        sender=cast("ClientSender", rec),
        cross_host=cast("CrossHostPump", rec) if cross_host else None,
        queries=cast("ClientQueries", rec),
        timing=FrameTiming(
            paint_clock=cast("PaintClock", rec) if clock else PaintClock(),
            meter=meter
            or FrameMeter(idle_interval_ms=lambda: 33.3, is_idling=lambda: False),
        ),
    )


class TestTheSocketsTurn:
    def test_it_accepts_pumps_and_polls_then_draws_under_one_deadline(self) -> None:
        rec = _Recorder()

        _turn(rec, cross_host=True).run(
            lambda: rec.calls.append("draw"), lambda: rec.calls.append("flush")
        )

        assert rec.calls == [
            "deadline-set",
            "accept",
            "accept-pending",
            "poll",
            "draw",
            "flush",
            "deadline-clear",
        ]

    def test_the_deadline_is_cleared_when_the_draw_raises(self) -> None:
        rec = _Recorder()

        def broken() -> None:
            raise RuntimeError("a frame that cannot draw")

        with pytest.raises(RuntimeError, match="cannot draw"):
            _turn(rec).run(broken)

        assert rec.calls[-1] == "deadline-clear"

    def test_with_no_cross_host_leg_nothing_is_pumped(self) -> None:
        rec = _Recorder()

        _turn(rec).run(lambda: None)

        assert "accept-pending" not in rec.calls


class TestWhatASwapReleases:
    def test_the_clock_the_held_acks_and_the_screenshot_in_that_order(self) -> None:
        rec = _Recorder()

        _turn(rec, clock=True).after_swap()

        assert rec.calls == ["swapped", "release-acks", "screenshot"]

    def test_the_capture_is_taken_before_the_swap_and_delivered_after(self) -> None:
        # The back buffer holds the drawn frame only until the swap; a front-buffer
        # read after it is blank on Mesa/GLX. So the pixels are read before the
        # swap and the reply, which must follow the acks, goes out after it.
        rec = _Recorder()
        turn = _turn(rec, clock=True)

        turn.before_swap()
        turn.after_swap()

        assert rec.calls == ["capture", "swapped", "release-acks", "screenshot"]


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


class TestShuttingDown:
    def test_it_closes_the_cross_host_leg(self) -> None:
        rec = _Recorder()

        _turn(rec, cross_host=True).shutdown()

        assert rec.calls == ["shutdown"]

    def test_with_no_cross_host_leg_it_closes_nothing(self) -> None:
        rec = _Recorder()

        _turn(rec).shutdown()

        assert rec.calls == []


class TestTheStandardTurn:
    def test_it_takes_its_turn_with_the_displays_own_frame_timing(self) -> None:
        rec = _Recorder()
        turn = FrameTurn.standard(
            sockets=cast("SocketListener", rec),
            sender=cast("ClientSender", rec),
            cross_host=None,
            queries=cast("ClientQueries", rec),
            meter=FrameMeter.standard(),
        )

        turn.run(lambda: rec.calls.append("draw"))

        assert "draw" in rec.calls
        assert isinstance(turn._timing, FrameTiming)  # test seam: built inside

    def test_it_registers_the_frame_meters_readout_with_the_queries(self) -> None:
        rec = _Recorder()
        meter = FrameMeter.standard()

        FrameTurn.standard(
            sockets=cast("SocketListener", rec),
            sender=cast("ClientSender", rec),
            cross_host=None,
            queries=cast("ClientQueries", rec),
            meter=meter,
        )

        assert rec.calls == ["serve-frame-perf"]
        assert rec.frame_perf() == meter.summary().to_payload()
