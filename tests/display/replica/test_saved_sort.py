"""SavedSort — a sort kept by column label; never saved differs from unsorted."""

from __future__ import annotations

from punt_lux.display.replica.saved_sort import SavedSort

_COLUMNS = ("A", "B", "C", "Status")


class TestIsSaved:
    def test_nothing_saved_is_not_saved(self) -> None:
        assert SavedSort().is_saved is False

    def test_an_empty_sort_is_a_saved_sort(self) -> None:
        assert SavedSort(()).is_saved is True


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

    def test_nothing_saved_leaves_nothing_to_restore(self) -> None:
        assert SavedSort().within(_COLUMNS) == ()

    def test_a_sort_saved_as_unsorted_leaves_nothing_to_restore(self) -> None:
        assert SavedSort(()).within(_COLUMNS) == ()
