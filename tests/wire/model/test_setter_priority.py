"""SetterPriority: which patch keys a kind's setters run first, and its validation."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.wire.model.elements import ButtonElement
from punt_lux.wire.model.setter_priority import SetterPriority

if TYPE_CHECKING:
    from collections.abc import Callable


def test_the_priority_keys_come_first_in_their_own_order() -> None:
    patch: dict[str, object] = {"x": 1, "b": 2, "y": 3, "a": 4}

    ordered = SetterPriority(("a", "b")).arrange(patch)

    assert list(ordered) == ["a", "b", "x", "y"]


def test_arranging_keeps_every_key_and_value_of_the_patch() -> None:
    patch: dict[str, object] = {"x": 1, "b": 2, "a": 3}

    assert SetterPriority(("a", "b")).arrange(patch) == patch


def test_a_priority_key_the_patch_lacks_is_skipped() -> None:
    patch: dict[str, object] = {"x": 1}

    assert list(SetterPriority(("a",)).arrange(patch)) == ["x"]


def test_no_priority_keeps_the_callers_order() -> None:
    patch: dict[str, object] = {"y": 1, "x": 2}

    assert list(SetterPriority(()).arrange(patch)) == ["y", "x"]


def test_a_kind_with_a_setter_for_every_priority_key_is_accepted() -> None:
    SetterPriority(("label",)).require_setters(ButtonElement)


def test_a_kind_naming_a_key_it_has_no_setter_for_is_refused() -> None:
    with pytest.raises(TypeError, match=r"ButtonElement.*\['c'\]"):
        SetterPriority(("label", "c")).require_setters(ButtonElement)


def _noop(value: object) -> None:
    """Stand in for a setter."""


def _getter(self: object) -> Callable[[object], None]:
    return _noop


def _button_with(body: dict[str, object]) -> type[ButtonElement]:
    """Return a ``ButtonElement`` kind with ``body`` as its class namespace."""
    return cast("type[ButtonElement]", type("_Kind", (ButtonElement,), body))


_PropertyBacked = _button_with({"_set_label": property(_getter)})
_SlotBacked = _button_with({"__slots__": ("_set_label",)})
_ClassBacked = _button_with({"_set_label": int})


@pytest.mark.parametrize("kind", [_PropertyBacked, _SlotBacked, _ClassBacked])
class TestOneRuleForWhatIsASetter:
    def test_the_element_does_not_call_it_patchable(
        self, kind: type[ButtonElement]
    ) -> None:
        assert kind.is_patchable("label") is False

    def test_require_setters_refuses_it(self, kind: type[ButtonElement]) -> None:
        with pytest.raises(TypeError, match=r"\['label'\]"):
            SetterPriority(("label",)).require_setters(kind)

    def test_a_patch_naming_it_is_a_value_error(
        self, kind: type[ButtonElement]
    ) -> None:
        with pytest.raises(ValueError, match="has no patchable field 'label'"):
            kind(id="b", label="x").apply_patch({"label": "y"})


def test_a_plain_method_is_patchable_and_a_setter_for_require_setters() -> None:
    SetterPriority(("label",)).require_setters(ButtonElement)
    assert ButtonElement.is_patchable("label") is True


def test_an_id_and_an_unknown_key_are_not_patchable() -> None:
    assert (ButtonElement.is_patchable("id"), ButtonElement.is_patchable("zz")) == (
        False,
        False,
    )
