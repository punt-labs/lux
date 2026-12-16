"""DeclaredColumns — the first record is adopted; only a replacement is a change."""

from __future__ import annotations

from punt_lux.display.replica.declared_columns import DeclaredColumns

_AB = ("A", "B")


def test_the_first_record_is_not_a_change() -> None:
    assert DeclaredColumns().record((1.0, 3.0), _AB) is False


def test_the_first_empty_record_is_not_a_change() -> None:
    assert DeclaredColumns().record((), ()) is False


def test_the_same_declaration_is_not_a_change() -> None:
    declared = DeclaredColumns()
    declared.record((1.0, 3.0), _AB)
    assert declared.record((1.0, 3.0), _AB) is False


def test_different_widths_are_a_change() -> None:
    declared = DeclaredColumns()
    declared.record((1.0, 3.0), _AB)
    assert declared.record((2.0, 3.0), _AB) is True


def test_widths_removed_after_being_supplied_are_a_change() -> None:
    declared = DeclaredColumns()
    declared.record((1.0, 3.0), _AB)
    assert declared.record((), _AB) is True


def test_reordered_labels_are_a_change() -> None:
    declared = DeclaredColumns()
    declared.record((), _AB)
    assert declared.record((), ("B", "A")) is True
