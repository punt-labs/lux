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
    assert "3 similar refusals suppressed" in messages[1]


def test_value_is_truncated() -> None:
    assert len(RefusalLog.clip("x" * 16000)) <= 203


def test_map_is_bounded(caplog: pytest.LogCaptureFixture) -> None:
    log = _log(_Clock(), capacity=3)
    with caplog.at_level(logging.WARNING):
        for i in range(10):
            log.refuse("Host", f"h{i}", "http", "/")
    assert log.tracked <= 3
