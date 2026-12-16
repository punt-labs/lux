"""SavedSort — a sort that was never saved differs from one saved as unsorted."""

from __future__ import annotations

from punt_lux.display.replica.saved_sort import SavedSort


class TestIsSaved:
    def test_nothing_saved_is_not_saved(self) -> None:
        assert SavedSort().is_saved is False

    def test_an_empty_sort_is_a_saved_sort(self) -> None:
        assert SavedSort(()).is_saved is True


class TestWithin:
    def test_it_drops_columns_past_the_count(self) -> None:
        assert SavedSort(((3, False), (1, True))).within(2) == ((1, True),)

    def test_it_keeps_priority_order(self) -> None:
        assert SavedSort(((1, True), (0, False))).within(2) == ((1, True), (0, False))

    def test_nothing_saved_leaves_nothing_to_restore(self) -> None:
        assert SavedSort().within(2) == ()

    def test_a_sort_saved_as_unsorted_leaves_nothing_to_restore(self) -> None:
        assert SavedSort(()).within(2) == ()
