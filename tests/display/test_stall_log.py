"""StallLog -- one line when painting resumes after a stall, and none otherwise."""

from __future__ import annotations

import logging
from typing import Self, final

import pytest

from punt_lux.display.stall_log import StallLog
from punt_lux.display.thread_usage import ProcessUsage, ThreadUsage, UsageReading

_IDLE_FRAME = 1.0 / 30.0


@final
class _Thread:
    """A clock and a thread's counters that move only when told to."""

    now: float
    running: float
    waiting: float | None  # None: the read failed
    faults: int
    process_cpu: float
    process_faults: int
    reads: int

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.now, self.running, self.waiting = 100.0, 1.0, 0.5
        self.faults, self.reads = 10, 0
        self.process_cpu, self.process_faults = 4.0, 200
        return self

    def clock(self) -> float:
        return self.now

    def read(self) -> UsageReading:
        self.reads += 1
        return UsageReading(
            ThreadUsage(self.running, self.waiting, self.faults),
            ProcessUsage(self.process_cpu, self.process_faults),
        )

    def paint(self, log: StallLog, frames: int, interval: float) -> None:
        for _ in range(frames):
            self.now += interval
            log.swapped()


@pytest.fixture(autouse=True)
def _capture_info(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="punt_lux.display.stall_log")


def _painting() -> tuple[_Thread, StallLog]:
    thread = _Thread()
    log = StallLog(clock=thread.clock, read_usage=thread.read)
    log.swapped()
    return thread, log


@pytest.mark.parametrize("interval", [1.0 / 60.0, _IDLE_FRAME, 2.0])
def test_ordinary_and_idle_paced_frames_write_nothing(
    caplog: pytest.LogCaptureFixture, interval: float
) -> None:
    thread, log = _painting()

    thread.paint(log, frames=200, interval=interval)

    assert caplog.records == []


def test_the_first_swap_is_not_a_stall_however_late(
    caplog: pytest.LogCaptureFixture,
) -> None:
    thread = _Thread()

    StallLog(clock=thread.clock, read_usage=thread.read).swapped()

    assert caplog.records == []


def test_a_stall_writes_one_line_once_painting_resumes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    thread, log = _painting()

    thread.now += 13.0
    thread.running += 0.5
    thread.waiting = 2.5
    thread.faults += 4000
    thread.process_cpu += 3.25
    thread.process_faults += 38000
    log.swapped()
    thread.paint(log, frames=100, interval=_IDLE_FRAME)

    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (
            logging.INFO,
            (
                "paint stall: no buffer swap for 13.0 s; render thread over the last "
                "13.0 s: running 0.50 s, waiting for a processor 2.00 s, "
                "otherwise 10.50 s, major page faults 4000; "
                "whole process, this thread included, over the same span: "
                "processor time 3.25 s, major page faults 38000"
            ),
        )
    ]


def test_a_stall_after_a_failed_reading_says_the_wait_is_unavailable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    thread = _Thread()
    thread.waiting = None
    log = StallLog(clock=thread.clock, read_usage=thread.read)
    log.swapped()

    thread.waiting = 900.0
    thread.now += 5.0
    log.swapped()

    assert "waiting for a processor unavailable" in caplog.text


def test_the_figures_name_the_span_they_cover_which_starts_before_the_gap(
    caplog: pytest.LogCaptureFixture,
) -> None:
    thread, log = _painting()
    thread.paint(log, frames=3, interval=0.25)

    thread.now += 5.0
    log.swapped()

    assert "no buffer swap for 5.0 s" in caplog.text
    assert "over the last 5.8 s" in caplog.text


def test_the_reading_is_refreshed_so_an_old_one_never_stretches_the_span(
    caplog: pytest.LogCaptureFixture,
) -> None:
    thread, log = _painting()
    thread.paint(log, frames=300, interval=_IDLE_FRAME)
    thread.faults += 9
    thread.paint(log, frames=90, interval=_IDLE_FRAME)

    thread.now += 5.0
    log.swapped()

    span = float(caplog.text.split("over the last ")[1].split(" s")[0])
    assert span <= 6.1
    assert "major page faults 0" in caplog.text


def test_the_counters_are_read_about_once_a_second_not_every_frame() -> None:
    thread, log = _painting()

    thread.paint(log, frames=600, interval=1.0 / 60.0)

    assert 9 <= thread.reads <= 11


def test_a_second_stall_is_measured_from_the_end_of_the_first(
    caplog: pytest.LogCaptureFixture,
) -> None:
    thread, log = _painting()
    thread.now += 3.0
    thread.faults += 50
    log.swapped()

    thread.now += 4.0
    log.swapped()

    assert len(caplog.records) == 2
    assert "over the last 4.0 s" in caplog.records[1].getMessage()
    assert "major page faults 0" in caplog.records[1].getMessage()
