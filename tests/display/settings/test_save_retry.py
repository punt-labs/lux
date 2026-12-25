"""SaveRetry -- when a save that failed is tried again."""

from __future__ import annotations

from punt_lux.display.settings.save_retry import SaveRetry


class Clock:
    """A clock the test moves."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _wait(retry: SaveRetry, clock: Clock) -> float:
    """Move the clock until a save is due; return how long that took."""
    started = clock.now
    while not retry.is_due:
        clock.now += 1.0
    return clock.now - started


def test_nothing_is_due_while_nothing_is_owed() -> None:
    clock = Clock()
    retry = SaveRetry(clock)
    clock.now = 1e9

    assert (retry.is_owed, retry.is_due) == (False, False)


def test_the_first_wait_is_a_second() -> None:
    clock = Clock()
    retry = SaveRetry(clock)
    retry.failed()

    assert (retry.is_owed, retry.is_due, _wait(retry, clock)) == (True, False, 1.0)


def test_each_wait_doubles_up_to_a_minute() -> None:
    clock = Clock()
    retry = SaveRetry(clock)
    waits = []
    for _ in range(8):
        retry.failed()
        waits.append(_wait(retry, clock))

    assert waits == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]


def test_only_the_first_failure_in_a_row_says_so() -> None:
    retry = SaveRetry(Clock())

    assert [retry.failed(), retry.failed()] == [True, False]


def test_a_success_clears_the_debt_and_the_wait() -> None:
    clock = Clock()
    retry = SaveRetry(clock)
    retry.failed()
    retry.failed()

    assert retry.succeeded() is True
    assert retry.is_owed is False
    assert retry.failed() is True
    assert _wait(retry, clock) == 1.0


def test_a_success_after_a_success_ends_no_failures() -> None:
    assert SaveRetry(Clock()).succeeded() is False
