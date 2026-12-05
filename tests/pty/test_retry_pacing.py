"""Retry pacing logs the first refusal, the cap, then only reminders."""

from __future__ import annotations

from punt_lux.pty.retry_pacing import RetryPacing


def pauses(count: int) -> list[tuple[int, float, bool]]:
    pacing = RetryPacing(0.5, 30.0, 10)
    return [
        (p.attempt, p.delay, p.log) for p in (pacing.refused() for _ in range(count))
    ]


def test_the_first_refusal_is_logged() -> None:
    assert pauses(1) == [(1, 0.5, True)]


def test_repeats_before_the_cap_are_quiet() -> None:
    assert [log for _, _, log in pauses(5)] == [True, False, False, False, False]


def test_the_delay_doubles_to_the_cap_and_stays() -> None:
    assert [delay for _, delay, _ in pauses(9)] == [
        0.5,
        1.0,
        2.0,
        4.0,
        8.0,
        16.0,
        30.0,
        30.0,
        30.0,
    ]


def test_reaching_the_cap_is_logged_once_more() -> None:
    logged = [attempt for attempt, _, log in pauses(9) if log]
    assert logged == [1, 6]  # attempt 6 waits 16 s and the next wait is the cap


def test_a_refusal_that_persists_is_reminded_every_tenth_attempt() -> None:
    logged = [attempt for attempt, _, log in pauses(30) if log]
    assert logged == [1, 6, 10, 20, 30]


def test_the_pause_names_the_wait_that_follows_it() -> None:
    pacing = RetryPacing(0.5, 30.0, 10)
    waits = [(p.delay, p.next_delay) for p in (pacing.refused() for _ in range(8))]
    assert waits[0] == (0.5, 1.0)
    assert waits[5] == (16.0, 30.0)  # the refusal that reaches the cap
    assert waits[6] == (30.0, 30.0)


def test_registering_after_refusals_is_worth_a_log_line_and_after_none_is_not() -> None:
    pacing = RetryPacing(0.5, 30.0, 10)
    assert not pacing.worth_reporting_success()
    pacing.refused()
    assert pacing.worth_reporting_success()
    assert pacing.attempts_made == 2
