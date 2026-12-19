"""FrameMarks: offered frames leave in order as the unsent bytes shrink."""

from __future__ import annotations

from punt_lux.display.connection.frame_marks import FrameMarks


def _offer(marks: FrameMarks, length: int, key: int) -> None:
    marks.appended(length)
    marks.mark(key)


def test_a_frame_has_left_once_the_bytes_after_it_are_all_that_remain() -> None:
    marks = FrameMarks()
    _offer(marks, 10, 1)
    _offer(marks, 15, 2)
    assert marks.take_left(15) == (1,)
    assert marks.take_left(1) == ()
    assert marks.take_left(0) == (2,)


def test_replies_count_toward_the_offsets() -> None:
    marks = FrameMarks()
    marks.appended(100)  # a reply
    _offer(marks, 10, 1)
    assert marks.take_left(10) == ()
    assert marks.take_left(0) == (1,)


def test_take_all_returns_the_rest_once() -> None:
    marks = FrameMarks()
    _offer(marks, 10, 1)
    assert marks.take_all() == (1,)
    assert marks.take_all() == ()
