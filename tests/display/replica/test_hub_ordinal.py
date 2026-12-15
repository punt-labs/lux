"""HubOrdinal reads the number a Hub put in a label."""

from __future__ import annotations

from itertools import islice

import pytest

from punt_lux.display.replica.hub_ordinal import HubOrdinal


@pytest.mark.parametrize(
    ("label", "number"),
    [("lux", 1), ("lux (2)", 2), ("lux (12)", 12), ("vox", 0), ("lux (x)", 0)],
)
def test_the_number_is_read_from_the_label(label: str, number: int) -> None:
    assert HubOrdinal(label, "lux").number == number


def test_the_hubs_number_is_tried_first() -> None:
    assert list(islice(HubOrdinal("lux (3)", "lux").candidates(), 4)) == [3, 1, 2, 3]


def test_without_a_number_the_lowest_is_tried_first() -> None:
    assert list(islice(HubOrdinal("vox", "lux").candidates(), 3)) == [1, 2, 3]
