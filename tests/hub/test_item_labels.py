"""ItemLabels: commands of one submenu in label order, equal labels numbered."""

from __future__ import annotations

from punt_lux.hub.item_labels import ItemLabels
from punt_lux.wire.model.menu_models import MenuAction


def _action(item_id: str, label: str) -> MenuAction:
    return MenuAction(id=item_id, label=label)


def _labels(actions: list[MenuAction]) -> dict[str, str]:
    return {a.id: a.label for a in actions}


def test_commands_come_back_in_label_order() -> None:
    numbered = ItemLabels().numbered([_action("1", "Build"), _action("2", "Beads")])

    assert [a.label for a in numbered] == ["Beads", "Build"]


def test_equal_labels_are_numbered_in_arrival_order() -> None:
    numbered = ItemLabels().numbered([_action("1", "Beads"), _action("2", "Beads")])

    assert _labels(numbered) == {"1": "Beads", "2": "Beads (2)"}


def test_a_number_never_lands_on_a_label_a_command_registered() -> None:
    numbered = ItemLabels().numbered(
        [_action("1", "Beads"), _action("2", "Beads"), _action("3", "Beads (2)")]
    )

    assert _labels(numbered) == {"1": "Beads", "2": "Beads (3)", "3": "Beads (2)"}


def test_a_newer_command_does_not_take_a_label_an_older_one_holds() -> None:
    labels = ItemLabels()
    labels.numbered([_action("new", "Beads")])

    read = labels.numbered([_action("old", "Beads"), _action("new", "Beads")])

    assert _labels(read) == {"new": "Beads", "old": "Beads (2)"}


def test_a_command_leaving_frees_its_label_without_renaming_the_rest() -> None:
    labels = ItemLabels()
    labels.numbered([_action(i, "Beads") for i in "abc"])

    read = labels.numbered([_action("a", "Beads"), _action("c", "Beads")])

    assert _labels(read) == {"a": "Beads", "c": "Beads (3)"}


def test_a_survivor_keeps_its_number_when_the_plain_holder_leaves() -> None:
    labels = ItemLabels()
    labels.numbered([_action("a", "Beads"), _action("b", "Beads")])

    read = labels.numbered([_action("b", "Beads")])

    assert _labels(read) == {"b": "Beads (2)"}
