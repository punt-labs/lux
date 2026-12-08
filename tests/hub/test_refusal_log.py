"""Tests for the guard's rate-limited refusal log."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.hub.refusal_log import RefusalLog

if TYPE_CHECKING:
    import pytest


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _log(clock: _Clock, capacity: int = 64) -> RefusalLog:
    return RefusalLog(window=60.0, capacity=capacity, clock=clock)


def test_repeat_inside_window_is_suppressed_and_counted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    log = _log(clock)
    with caplog.at_level(logging.WARNING):
        for _ in range(4):
            log.refuse("Host", "evil.example", "http", "/scenes")
        clock.now = 61.0
        log.refuse("Host", "evil.example", "http", "/scenes")
    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 2
    assert "3 earlier refusals not logged" in messages[1]


def test_value_is_truncated() -> None:
    assert len(RefusalLog.clip("x" * 16000)) <= 203


def test_many_distinct_values_cannot_flood_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    log = RefusalLog(window=60.0, capacity=64, clock=clock)
    with caplog.at_level(logging.WARNING):
        for i in range(1000):
            log.refuse("non-loopback Host", f"a{i}.evil.example", "http", "/")
    assert len(caplog.records) == RefusalLog.LINES_PER_WINDOW


def test_the_first_line_after_an_overflow_reports_the_dropped_count(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    log = RefusalLog(window=60.0, capacity=64, clock=clock)
    budget = RefusalLog.LINES_PER_WINDOW
    with caplog.at_level(logging.WARNING):
        for i in range(budget + 7):
            log.refuse("non-loopback Host", f"a{i}.evil.example", "http", "/")
        clock.now = 61.0
        log.refuse("non-loopback Host", "fresh.example", "http", "/")
    last = caplog.records[-1].getMessage()
    assert "fresh.example" in last
    assert "7 earlier refusals not logged" in last


def test_a_skipped_repeat_is_reported_by_the_next_line_for_any_value(
    caplog: pytest.LogCaptureFixture,
) -> None:
    log = _log(_Clock(), capacity=1)
    with caplog.at_level(logging.WARNING):
        log.refuse("Host", "h0", "http", "/")
        log.refuse("Host", "h0", "http", "/")
        log.refuse("Host", "h1", "http", "/")
    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 2
    assert "h1" in messages[1]
    assert "1 earlier refusals not logged" in messages[1]


def test_map_is_bounded(caplog: pytest.LogCaptureFixture) -> None:
    log = _log(_Clock(), capacity=3)
    with caplog.at_level(logging.WARNING):
        for i in range(10):
            log.refuse("Host", f"h{i}", "http", "/")
    assert log.tracked <= 3
