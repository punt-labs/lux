"""FirstReport warns for a condition at intervals and logs repeats at debug."""

from __future__ import annotations

import logging

import pytest

from punt_lux.kernel.first_report import LASTED_S, REMIND_AFTER_S, FirstReport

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


class _Clock:
    """Monotonic seconds that move only when a test says so."""

    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def test_a_condition_that_persists_warns_again_after_the_interval(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    report = FirstReport(_LOGGER, clock=clock)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        for minutes in (0, 5, 10, 11, 20):
            clock.now = 1_000.0 + minutes * 60
            report.report("a", "x")
    assert _levels(caplog) == [
        logging.WARNING,
        logging.DEBUG,
        logging.WARNING,
        logging.DEBUG,
        logging.WARNING,
    ]


def test_conditions_past_the_cap_are_summed_up_again_after_the_interval(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    report = FirstReport(_LOGGER, limit=1, clock=clock)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        report.report("a", "x")
        report.report("b", "x")
        report.report("c", "x")
        clock.now += 600
        report.report("d", "x")
    assert [r.levelno for r in caplog.records if r.levelno >= logging.WARNING] == [
        logging.WARNING,
        logging.WARNING,
        logging.WARNING,
    ]


@pytest.mark.parametrize(
    ("held", "second"),
    [(1.0, logging.DEBUG), (LASTED_S, logging.WARNING)],
    ids=["brief", "lasted"],
)
def test_a_recovery_counts_only_once_it_has_lasted(
    caplog: pytest.LogCaptureFixture, held: float, second: int
) -> None:
    clock = _Clock()
    report = FirstReport(_LOGGER, clock=clock)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        report.report("a", "x")
        report.recovered()
        clock.now += held
        report.report("a", "x")
    assert _levels(caplog) == [logging.WARNING, second]


def test_a_lasting_recovery_noted_again_and_again_still_counts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    report = FirstReport(_LOGGER, clock=clock)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        report.report("a", "x")
        for _ in range(4):
            report.recovered()
            clock.now += LASTED_S / 2
        report.report("a", "x")
    assert _levels(caplog) == [logging.WARNING, logging.WARNING]


def test_a_quiet_condition_gives_its_place_to_a_new_one(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    report = FirstReport(_LOGGER, limit=2, clock=clock)
    report.report("old", "x")
    report.report("busy", "x")
    clock.now += REMIND_AFTER_S / 2
    report.report("busy", "x")
    clock.now += REMIND_AFTER_S / 2
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        caplog.clear()
        report.report("new", "named")
    assert [r.getMessage() for r in caplog.records] == ["named"]
    assert _levels(caplog) == [logging.WARNING]
    assert report.remembered == 2


def test_a_report_made_at_info_is_repeated_at_info(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    report = FirstReport(_LOGGER, level=logging.INFO, clock=clock)
    with caplog.at_level(logging.DEBUG, logger=_LOGGER.name):
        for _ in range(2):
            report.report("a", "x")
            report.report("a", "x")
            clock.now += REMIND_AFTER_S
    assert _levels(caplog) == [logging.INFO, logging.DEBUG, logging.INFO, logging.DEBUG]
