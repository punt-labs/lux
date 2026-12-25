"""ItemLabels: commands of one submenu in label order, equal labels numbered."""

from __future__ import annotations

from punt_lux.hub.item_labels import ItemLabels
from punt_lux.wire.model.menu_models import MenuAction


def _action(item_id: str, label: str) -> MenuAction:
    return MenuAction(id=item_id, label=label)


def _labels(actions: list[MenuAction]) -> dict[str, str]:
    return {a.id: a.label for a in actions}


def test_commands_come_back_in_label_order() -> None:
    numbered = ItemLabels().numbered([_action("1", "Build"), _action("2", "Alerts")])

    assert [a.label for a in numbered] == ["Alerts", "Build"]


def test_equal_labels_are_numbered_in_arrival_order() -> None:
    numbered = ItemLabels().numbered([_action("1", "Alerts"), _action("2", "Alerts")])

    assert _labels(numbered) == {"1": "Alerts", "2": "Alerts (2)"}


def test_a_number_never_lands_on_a_label_a_command_registered() -> None:
    numbered = ItemLabels().numbered(
        [_action("1", "Alerts"), _action("2", "Alerts"), _action("3", "Alerts (2)")]
    )

    assert _labels(numbered) == {"1": "Alerts", "2": "Alerts (3)", "3": "Alerts (2)"}


def test_a_newer_command_does_not_take_a_label_an_older_one_holds() -> None:
    labels = ItemLabels()
    labels.numbered([_action("new", "Alerts")])

    read = labels.numbered([_action("old", "Alerts"), _action("new", "Alerts")])

    assert _labels(read) == {"new": "Alerts", "old": "Alerts (2)"}


def test_a_command_leaving_frees_its_label_without_renaming_the_rest() -> None:
    labels = ItemLabels()
    labels.numbered([_action(i, "Alerts") for i in "abc"])

    read = labels.numbered([_action("a", "Alerts"), _action("c", "Alerts")])

    assert _labels(read) == {"a": "Alerts", "c": "Alerts (3)"}


def test_a_survivor_keeps_its_number_when_the_plain_holder_leaves() -> None:
    labels = ItemLabels()
    labels.numbered([_action("a", "Alerts"), _action("b", "Alerts")])

    read = labels.numbered([_action("b", "Alerts")])

    assert _labels(read) == {"b": "Alerts (2)"}


def test_a_leading_command_comes_before_every_label() -> None:
    leading = MenuAction(id="1", label="New terminal", leading=True)

    numbered = ItemLabels().numbered([_action("2", "Aider"), leading])

    assert [a.label for a in numbered] == ["New terminal", "Aider"]
