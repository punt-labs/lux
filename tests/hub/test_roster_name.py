"""RosterName: the name the roster gave a session, and what it is a number of."""

from __future__ import annotations

from punt_lux.hub.roster_name import RosterName


def test_an_unnumbered_name_is_its_own_base() -> None:
    assert RosterName.unnumbered("lux") == RosterName("lux", "lux")


def test_paired_joins_each_label_to_its_base() -> None:
    names = RosterName.paired({"a": "lux", "b": "lux (2)"}, {"a": "lux", "b": "lux"})

    assert names == {"a": RosterName("lux", "lux"), "b": RosterName("lux (2)", "lux")}


def test_paired_keeps_the_order_of_the_labels() -> None:
    names = RosterName.paired({"b": "y", "a": "x"}, {"a": "x", "b": "y"})

    assert list(names) == ["b", "a"]


def test_paired_of_nothing_is_nothing() -> None:
    assert RosterName.paired({}, {}) == {}
