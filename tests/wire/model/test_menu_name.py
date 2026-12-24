"""What a client's menu name is, and how a set of them stays readable.

A name prints as one string, but it is a base and an ordinal: the base is what a
person calls the holder, the ordinal only separates holders that read the same
way. The first of a name prints bare, a later one carries its number.

Over a set of them, a held name never changes while its holder stays. Taking a
name hands out the lowest free one; dropping a holder frees its name and moves
nobody, so a survivor is never promoted to a freed plain name.
"""

from __future__ import annotations

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.menu_name import MenuName, MenuNames


class TestWhatANameReadsAs:
    """The label is the whole of what the menu shows for a client."""

    def test_the_first_of_a_name_prints_bare(self) -> None:
        assert MenuName("lux").label == "lux"

    def test_a_later_one_carries_its_number(self) -> None:
        assert MenuName("lux", 2).label == "lux (2)"

    def test_the_ordinal_one_is_the_bare_base(self) -> None:
        """Plain and numbered are one kind of value, so nothing case-splits on it."""
        assert MenuName("lux", 1).label == MenuName("lux").label


def _held(*holders: str) -> MenuNames[ConnectionId]:
    """Names for each of *holders*, all of one base, taken in the order given."""
    names: MenuNames[ConnectionId] = MenuNames()
    for holder in holders:
        names.take(ConnectionId(holder), "lux")
    return names


class TestTakingANameForAHolder:
    """What a holder is called from the moment it takes a name."""

    def test_the_first_holder_of_a_base_takes_it_bare(self) -> None:
        assert _held("a").labels() == {ConnectionId("a"): "lux"}

    def test_each_holder_after_it_is_numbered(self) -> None:
        assert list(_held("a", "b", "c").labels().values()) == [
            "lux",
            "lux (2)",
            "lux (3)",
        ]

    def test_taking_twice_leaves_a_holder_with_the_name_it_had(self) -> None:
        """Taking is the one operation that adds, so it can never rename anybody."""
        names = _held("a", "b")

        names.take(ConnectionId("b"), "lux")

        assert names.labels()[ConnectionId("b")] == "lux (2)"

    def test_holders_of_different_bases_never_number_each_other(self) -> None:
        names: MenuNames[ConnectionId] = MenuNames()
        names.take(ConnectionId("a"), "lux")
        names.take(ConnectionId("b"), "voxd")

        assert names.labels() == {ConnectionId("a"): "lux", ConnectionId("b"): "voxd"}


class TestAHeldNameNeverChanges:
    """Nobody is renamed while it stays; a freed name goes to the next newcomer."""

    def test_the_survivor_of_two_keeps_its_number(self) -> None:
        names = _held("a", "b")

        names.drop([ConnectionId("a")])

        assert names.labels() == {ConnectionId("b"): "lux (2)"}

    def test_a_departure_moves_nobody(self) -> None:
        names = _held("a", "b", "c")

        names.drop([ConnectionId("a")])

        assert names.labels() == {
            ConnectionId("b"): "lux (2)",
            ConnectionId("c"): "lux (3)",
        }

    def test_dropping_a_number_moves_nobody(self) -> None:
        names = _held("a", "b", "c")

        names.drop([ConnectionId("b")])

        assert names.labels() == {
            ConnectionId("a"): "lux",
            ConnectionId("c"): "lux (3)",
        }

    def test_a_base_that_reads_like_a_label_stays_numbered_against_it(self) -> None:
        names: MenuNames[ConnectionId] = MenuNames()
        names.take(ConnectionId("a"), "lux")
        names.take(ConnectionId("b"), "lux")
        names.take(ConnectionId("c"), "lux (2)")

        names.drop([ConnectionId("a")])

        assert names.labels() == {
            ConnectionId("b"): "lux (2)",
            ConnectionId("c"): "lux (2) (2)",
        }

    def test_the_freed_plain_name_goes_to_the_next_newcomer(self) -> None:
        names = _held("a", "b")

        names.drop([ConnectionId("a")])
        names.take(ConnectionId("c"), "lux")

        assert names.labels() == {
            ConnectionId("b"): "lux (2)",
            ConnectionId("c"): "lux",
        }

    def test_the_freed_number_goes_to_the_next_holder_to_take_one(self) -> None:
        names = _held("a", "b", "c")

        names.drop([ConnectionId("b")])
        names.take(ConnectionId("d"), "lux")

        assert names.labels()[ConnectionId("d")] == "lux (2)"

    def test_holders_of_other_bases_are_left_alone(self) -> None:
        names = _held("a", "b")
        names.take(ConnectionId("vox"), "voxd")

        names.drop([ConnectionId("a")])

        assert names.labels()[ConnectionId("vox")] == "voxd"

    def test_dropping_a_holder_that_held_no_name_changes_nothing(self) -> None:
        names = _held("a", "b")

        names.drop([ConnectionId("never-took-one")])

        assert names.labels() == {
            ConnectionId("a"): "lux",
            ConnectionId("b"): "lux (2)",
        }

    def test_dropping_the_same_holder_twice_is_no_error(self) -> None:
        names = _held("a")

        names.drop([ConnectionId("a")])
        names.drop([ConnectionId("a")])

        assert names.labels() == {}


class TestRebasingAHolder:
    def test_it_takes_a_free_name_bare(self) -> None:
        names = _held("a")

        names.rebase(ConnectionId("a"), "vox")

        assert names.labels() == {ConnectionId("a"): "vox"}

    def test_a_base_someone_else_holds_is_numbered(self) -> None:
        names = _held("a")
        names.take(ConnectionId("b"), "vox")

        names.rebase(ConnectionId("a"), "vox")

        assert names.labels()[ConnectionId("a")] == "vox (2)"

    def test_the_same_base_keeps_the_number_held(self) -> None:
        names = _held("a", "b")
        names.drop([ConnectionId("a")])
        before = names.labels()

        names.rebase(ConnectionId("b"), before[ConnectionId("b")].split(" ")[0])

        assert names.labels() == before

    def test_nobody_else_moves(self) -> None:
        names = _held("a", "b", "c")
        before = names.labels()

        names.rebase(ConnectionId("a"), "vox")

        after = names.labels()
        assert [after[ConnectionId(h)] for h in ("b", "c")] == [
            before[ConnectionId(h)] for h in ("b", "c")
        ]

    def test_the_freed_name_goes_to_the_next_newcomer(self) -> None:
        names = _held("a", "b")
        freed = names.labels()[ConnectionId("a")]
        base = names.bases()[ConnectionId("a")]
        names.rebase(ConnectionId("a"), "vox")

        names.take(ConnectionId("c"), base)

        assert names.labels()[ConnectionId("c")] == freed

    def test_a_holder_with_no_name_is_given_none(self) -> None:
        names = _held("a")

        names.rebase(ConnectionId("never-took-one"), "vox")

        assert ConnectionId("never-took-one") not in names.labels()


class TestSyncingToWhatIsWanted:
    """A holder is never renamed; a literal colliding with a held one is numbered."""

    def test_a_holder_keeps_its_label_when_a_literal_arrives_that_matches_it(
        self,
    ) -> None:
        names: MenuNames[str] = MenuNames()
        names.sync({"a": "lux", "b": "lux"})

        held = names.sync({"a": "lux", "b": "lux", "c": "lux (2)"})

        assert held == {"a": "lux", "b": "lux (2)", "c": "lux (2) (2)"}

    def test_literals_arriving_together_are_all_reserved_before_numbering(
        self,
    ) -> None:
        names: MenuNames[str] = MenuNames()

        held = names.sync({"a": "lux", "b": "lux", "c": "lux (2)"})

        assert held == {"a": "lux", "b": "lux (3)", "c": "lux (2)"}

    def test_a_holder_no_longer_wanted_frees_its_label(self) -> None:
        names: MenuNames[str] = MenuNames()
        names.sync({"a": "lux", "b": "x"})

        held = names.sync({"b": "x", "c": "lux"})

        assert held == {"b": "x", "c": "lux"}
