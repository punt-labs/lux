"""When an unread notice is sent again."""

from __future__ import annotations

from typing import Self, final

import pytest

from punt_lux.hub.notice_schedule import NoticeSchedule


@final
class _Clock:
    _now: float

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 100.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def test_nothing_is_due_before_a_notice_is_sent() -> None:
    with pytest.raises(LookupError):
        _ = NoticeSchedule(_Clock()).due_in
    assert not NoticeSchedule(_Clock()).is_armed


def test_the_first_repeat_is_due_after_a_minute() -> None:
    clock = _Clock()
    schedule = NoticeSchedule(clock)
    schedule.sent()
    clock.advance(45)
    assert schedule.due_in == 15


def test_an_overdue_repeat_is_due_now() -> None:
    clock = _Clock()
    schedule = NoticeSchedule(clock)
    schedule.sent()
    clock.advance(75)
    assert schedule.due_in == 0


def test_repeats_double_up_to_ten_minutes_and_never_stop() -> None:
    clock = _Clock()
    schedule = NoticeSchedule(clock)
    schedule.sent()
    waits = []
    for _ in range(7):
        waits.append(schedule.due_in)
        clock.advance(schedule.due_in)
        schedule.repeated()
    assert waits == [60, 120, 240, 480, 600, 600, 600]


def test_a_new_burst_starts_again_at_a_minute() -> None:
    schedule = NoticeSchedule(_Clock())
    schedule.sent()
    schedule.repeated()
    schedule.sent()
    assert schedule.due_in == 60


def test_reading_the_inbox_settles_the_schedule() -> None:
    schedule = NoticeSchedule(_Clock())
    schedule.sent()
    schedule.settle()
    assert not schedule.is_armed
