"""SavedSort — a sort kept by column label and occurrence, never by index."""

from __future__ import annotations

from punt_lux.display.replica.no_saved_sort import NoSavedSort
from punt_lux.display.replica.saved_sort import SavedSort

_COLUMNS = ("A", "B", "C", "Status")


class TestNoSavedSort:
    def test_it_leaves_nothing_to_restore(self) -> None:
        assert NoSavedSort().within(_COLUMNS) == ()


class TestFromLive:
    def test_it_names_each_sorted_column_by_its_label(self) -> None:
        saved = SavedSort.from_live(((3, False), (0, True)), _COLUMNS)
        assert saved.within(_COLUMNS) == ((3, False), (0, True))


class TestWithin:
    def test_a_sort_follows_its_column_to_a_new_index(self) -> None:
        saved = SavedSort.from_live(((3, False),), _COLUMNS)
        assert saved.within(("A", "Status", "B", "C")) == ((1, False),)

    def test_a_column_that_is_gone_takes_its_sort_with_it(self) -> None:
        saved = SavedSort.from_live(((3, False), (1, True)), _COLUMNS)
        assert saved.within(("A", "B", "C")) == ((1, True),)

    def test_it_keeps_priority_order(self) -> None:
        saved = SavedSort.from_live(((1, True), (0, False)), _COLUMNS)
        assert saved.within(_COLUMNS) == ((1, True), (0, False))

    def test_a_sort_saved_as_unsorted_leaves_nothing_to_restore(self) -> None:
        assert SavedSort.from_live((), _COLUMNS).within(_COLUMNS) == ()

    def test_columns_sharing_a_label_are_told_apart_by_occurrence(self) -> None:
        columns = ("X", "X", "Y", "X")
        saved = SavedSort.from_live(((3, False),), columns)
        assert saved.within(columns) == ((3, False),)

    def test_a_duplicate_label_follows_its_occurrence_when_columns_move(self) -> None:
        saved = SavedSort.from_live(((3, False),), ("X", "X", "Y", "X"))
        assert saved.within(("Y", "X", "X", "X")) == ((3, False),)

    def test_a_duplicate_that_no_longer_exists_is_dropped(self) -> None:
        saved = SavedSort.from_live(((3, False),), ("X", "X", "Y", "X"))
        assert saved.within(("X", "X", "Y")) == ()
