"""DistinctText: equal lines are told apart, the oldest keeping its text."""

from __future__ import annotations

from punt_lux.display.menus.distinct_text import DistinctText


def test_a_line_that_reads_alone_is_ordinal_one() -> None:
    assert DistinctText.ordinals(["Beads", "Build"]) == [1, 1]


def test_a_repeated_line_takes_the_next_ordinal() -> None:
    assert DistinctText.ordinals(["Beads", "Beads", "Beads"]) == [1, 2, 3]


def test_an_ordinal_never_lands_on_a_line_already_reading_that_way() -> None:
    assert DistinctText.ordinals(["Beads", "Beads (2)", "Beads"]) == [1, 1, 3]


def test_ordinal_one_is_the_plain_text() -> None:
    assert (DistinctText.shown("Beads", 1), DistinctText.shown("Beads", 2)) == (
        "Beads",
        "Beads (2)",
    )
