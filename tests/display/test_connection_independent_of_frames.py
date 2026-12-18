"""The Display answers its Hub at once, whatever its frame rate.

A hidden or unchanging window idles to about one frame a second.  The Hub's
handshake, ping and grace waits are one second each, so a Display that serves
its sockets only inside a frame misses them all.  These tests drive the render
thread at one frame a second and require every answer inside 100 ms.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from punt_lux.wire.model import ConnectMessage, PingMessage
from punt_lux.wire.model.identity import HubId
from tests.display.idle_display import IdleDisplay, Probe

_BOUND_SECONDS = 0.1
_HUB = HubId("pembroke", 123)


@pytest.fixture
def display() -> Iterator[IdleDisplay]:
    shown = IdleDisplay()
    shown.start()
    time.sleep(0.2)  # just after the first frame, so the next one is 0.8 s away
    yield shown
    shown.stop()


_NOT_YET = pytest.mark.xfail(
    strict=True,
    reason="PL-2239: the Display serves its sockets only inside a frame",
)


class TestIdleDisplayAnswers:
    @_NOT_YET
    def test_a_dial_is_greeted_accepted_and_ponged_within_100ms(
        self, display: IdleDisplay
    ) -> None:
        probe = Probe(display.socket_path)
        try:
            ready = probe.await_frame("ready")
            probe.send(
                ConnectMessage(name="probe", kind="test", hub_id=_HUB.wire_token), 1
            )
            connect_accepted = probe.await_frame("accepted")
            probe.send(PingMessage(ts=1.0), 2)
            ping_accepted = probe.await_frame("accepted")
            pong = probe.await_frame("pong")
        finally:
            probe.close()
        waits = {
            "Ready": ready,
            "Accepted(connect)": connect_accepted,
            "Accepted(ping)": ping_accepted,
            "Pong": pong,
        }
        assert max(waits.values()) <= _BOUND_SECONDS, waits

    @_NOT_YET
    def test_eight_queued_dials_all_get_ready_within_100ms(
        self, display: IdleDisplay
    ) -> None:
        probes = [Probe(display.socket_path) for _ in range(8)]
        try:
            started = time.monotonic()
            ready = [probe.await_frame("ready") for probe in probes]
            elapsed = time.monotonic() - started
        finally:
            for probe in probes:
                probe.close()
        assert elapsed <= _BOUND_SECONDS, f"{elapsed:.3f} s for 8 dials: {ready}"
