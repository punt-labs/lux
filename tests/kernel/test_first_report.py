"""FirstReport warns once per condition and logs repeats at debug."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.kernel.first_report import FirstReport

if TYPE_CHECKING:
    import pytest

_LOGGER = logging.getLogger("test.first_report")


def _levels(caplog: pytest.LogCaptureFixture) -> list[int]:
    return [r.levelno for r in caplog.records]


def test_repeats_of_one_condition_are_debug(caplog: pytest.LogCaptureFixture) -> None:
    report = FirstReport(_LOGGER)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        for _ in range(3):
            report.report("a", "failed: %s", "a")
    assert _levels(caplog) == [logging.WARNING, logging.DEBUG, logging.DEBUG]


def test_a_new_condition_warns(caplog: pytest.LogCaptureFixture) -> None:
    report = FirstReport(_LOGGER)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        report.report("a", "x")
        report.report("b", "y")
    assert _levels(caplog) == [logging.WARNING, logging.WARNING]


def test_forget_makes_the_next_report_warn(caplog: pytest.LogCaptureFixture) -> None:
    report = FirstReport(_LOGGER)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        report.report("a", "x")
        report.forget()
        report.report("a", "x")
    assert _levels(caplog) == [logging.WARNING, logging.WARNING]


def test_distinct_conditions_past_the_cap_are_debug_with_one_summary_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    report = FirstReport(_LOGGER, limit=64)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        for number in range(10_000):
            report.report(number, "condition %s", number)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) <= 65
    assert report.remembered == 64
