"""``DatasetIds`` keeps a dataset's ids through its owner's rows patch only."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements import TableElement
from punt_lux.wire.model.elements.dataset_ids import DatasetIds

_IDS = frozenset({"a", "b"})


def test_a_new_dataset_names_no_rows() -> None:
    assert DatasetIds().ids == frozenset()


def test_declared_ids_are_read_back() -> None:
    dataset = DatasetIds()
    dataset.record(_IDS)
    assert dataset.ids == _IDS


def test_an_outside_refresh_clears_the_ids() -> None:
    dataset = DatasetIds()
    dataset.record(_IDS)
    dataset.refreshed()
    assert dataset.ids == frozenset()


def test_a_refresh_inside_owning_keeps_the_ids() -> None:
    dataset = DatasetIds()
    with dataset.owning(_IDS):
        dataset.refreshed()
        assert dataset.ids == _IDS


def test_the_ids_survive_the_owning_block() -> None:
    dataset = DatasetIds()
    with dataset.owning(_IDS):
        pass
    assert dataset.ids == _IDS


def test_a_refresh_after_owning_clears_the_ids_again() -> None:
    dataset = DatasetIds()
    with dataset.owning(_IDS):
        pass
    dataset.refreshed()
    assert dataset.ids == frozenset()


def test_an_error_inside_owning_still_ends_the_ownership() -> None:
    dataset = DatasetIds()
    with pytest.raises(RuntimeError), dataset.owning(_IDS):
        raise RuntimeError("patch refused")
    dataset.refreshed()
    assert dataset.ids == frozenset()


def test_an_error_inside_owning_restores_the_ids_declared_before() -> None:
    dataset = DatasetIds()
    dataset.record(_IDS)
    with pytest.raises(RuntimeError), dataset.owning(frozenset({"x", "y", "z"})):
        raise RuntimeError("patch refused")
    assert dataset.ids == _IDS


def test_a_rows_patch_that_fails_validation_leaves_the_dataset_ids_as_they_were() -> (
    None
):
    table = TableElement(id="t", columns=["id", "s"], rows=[["a", "x"]])
    with (
        pytest.raises(ValueError, match="1 cell"),
        table.owning_dataset(frozenset({"a", "b", "c"})),
    ):
        table.apply_patch({"rows": [["a"]]})
    assert table.known_row_ids == frozenset({"a"})
