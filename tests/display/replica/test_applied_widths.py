"""AppliedWidths — the first record is adopted; only a replacement is a change."""

from __future__ import annotations

from punt_lux.display.replica.applied_widths import AppliedWidths


def test_the_first_record_is_not_a_change() -> None:
    assert AppliedWidths().record((1.0, 3.0)) is False


def test_the_first_empty_record_is_not_a_change() -> None:
    assert AppliedWidths().record(()) is False


def test_the_same_widths_are_not_a_change() -> None:
    widths = AppliedWidths()
    widths.record((1.0, 3.0))
    assert widths.record((1.0, 3.0)) is False


def test_different_widths_are_a_change() -> None:
    widths = AppliedWidths()
    widths.record((1.0, 3.0))
    assert widths.record((2.0, 3.0)) is True


def test_widths_removed_after_being_supplied_are_a_change() -> None:
    widths = AppliedWidths()
    widths.record((1.0, 3.0))
    assert widths.record(()) is True
