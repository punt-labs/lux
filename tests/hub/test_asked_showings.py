"""AskedShowings — a mark names the showing it was set for."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.hub.asked_showings import AskedShowings
from punt_lux.wire.model.frame_generation import FrameGeneration

if TYPE_CHECKING:
    import pytest

_ONE = FrameGeneration(boot="b", serial=1)
_TWO = FrameGeneration(boot="b", serial=2)


def test_a_first_ask_is_new() -> None:
    assert AskedShowings().ask("f", _ONE)


def test_a_second_ask_of_the_same_showing_is_not_new() -> None:
    asked = AskedShowings()
    asked.ask("f", _ONE)

    assert not asked.ask("f", _ONE)


def test_an_ask_of_a_newer_showing_replaces_the_older_mark() -> None:
    asked = AskedShowings()
    asked.ask("f", _ONE)

    assert asked.ask("f", _TWO)


def test_an_answer_for_an_older_showing_leaves_the_newer_mark() -> None:
    asked = AskedShowings()
    asked.ask("f", _ONE)
    asked.ask("f", _TWO)

    asked.answered("f", _ONE)

    assert not asked.ask("f", _TWO)


def test_a_matching_answer_clears_the_mark() -> None:
    asked = AskedShowings()
    asked.ask("f", _TWO)

    asked.answered("f", _TWO)

    assert asked.ask("f", _TWO)


def test_forget_clears_whatever_showing_the_mark_names() -> None:
    asked = AskedShowings()
    asked.ask("f", _TWO)

    asked.forget("f")

    assert asked.ask("f", _TWO)


def test_marks_of_other_frames_are_independent() -> None:
    asked = AskedShowings()
    asked.ask("f", _ONE)

    assert asked.ask("g", _ONE)


def test_an_answer_reports_whether_it_cleared_a_stale_or_absent_mark() -> None:
    asked = AskedShowings()
    assert asked.answered("f", _ONE) == "absent"
    asked.ask("f", _TWO)
    assert asked.answered("f", _ONE) == "stale"
    assert asked.answered("f", _TWO) == "cleared"


def test_a_stale_answer_is_logged_at_info(caplog: pytest.LogCaptureFixture) -> None:
    asked = AskedShowings()
    asked.ask("f", _TWO)

    with caplog.at_level(logging.INFO, logger="punt_lux.hub.asked_showings"):
        asked.answered("f", _ONE)

    assert "answer for frame f was stale" in caplog.text
