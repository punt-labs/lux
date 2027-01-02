"""A refused hello holds the redial off for the long interval, however it was worded."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from punt_lux.display.connection.redial_policy import (
    RECONNECT_S,
    REFUSAL_RETRY_S,
    RedialPolicy,
)


class _Clock:
    now: float

    def __new__(cls) -> _Clock:
        self = super().__new__(cls)
        self.now = 100.0
        return self


@pytest.fixture
def clock() -> Iterator[_Clock]:
    clock = _Clock()
    with patch(
        "punt_lux.display.connection.redial_policy.time",
        SimpleNamespace(monotonic=lambda: clock.now),
    ):
        yield clock


def test_a_hello_refusal_takes_the_long_backoff(clock: _Clock) -> None:
    policy = RedialPolicy()
    policy.failed("mismatch; restart luxd-pty", is_refusal=True, is_idle=False)
    clock.now += RECONNECT_S * 5
    assert policy.seconds_until_due() > 0  # a short reconnect would be due by now
    clock.now += REFUSAL_RETRY_S
    assert policy.seconds_until_due() == 0.0


def test_any_other_failure_redials_after_the_short_interval(clock: _Clock) -> None:
    policy = RedialPolicy()
    policy.failed("gone", is_refusal=False, is_idle=False)
    clock.now += RECONNECT_S + 0.5
    assert policy.seconds_until_due() == 0.0


@pytest.mark.usefixtures("clock")
def test_a_dial_is_due_at_once_before_any_failure() -> None:
    assert RedialPolicy().seconds_until_due() == 0.0


@pytest.mark.usefixtures("clock")
def test_a_link_that_connects_and_fails_over_and_over_warns_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    policy = RedialPolicy()
    for _ in range(5):
        policy.connected()
        policy.failed("gone", is_refusal=False, is_idle=False)
    assert [r.levelno for r in caplog.records] == [logging.WARNING]


def test_a_lost_spare_is_reported_without_delaying_the_next_stream(
    clock: _Clock, caplog: pytest.LogCaptureFixture
) -> None:
    policy = RedialPolicy()
    policy.spare_lost("the Hub on okinos: unused connection failed: reset")
    assert policy.seconds_until_due() == 0.0
    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert "okinos: unused connection failed: reset" in record.getMessage()
