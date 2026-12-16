"""AbcFieldRealization: the Hub refuses a patch field the element cannot set."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.hub.field_realization import AbcFieldRealization
from punt_lux.wire.model.elements import ButtonElement

if TYPE_CHECKING:
    from collections.abc import Callable


def _noop(value: object) -> None:
    """Stand in for a setter."""


def _getter(self: object) -> Callable[[object], None]:
    return _noop


def _kind(body: dict[str, object]) -> type[ButtonElement]:
    """Return a ``ButtonElement`` kind with ``body`` as its class namespace."""
    return cast("type[ButtonElement]", type("_Kind", (ButtonElement,), body))


_UNSETTABLE = {
    "property": _kind({"_set_label": property(_getter)}),
    "slot": _kind({"__slots__": ("_set_label",)}),
    "class": _kind({"_set_label": int}),
}


@pytest.mark.parametrize("kind", _UNSETTABLE.values(), ids=_UNSETTABLE.keys())
def test_a_field_whose_setter_is_not_a_plain_method_is_refused(
    kind: type[ButtonElement],
) -> None:
    rejection = AbcFieldRealization(kind(id="b", label="x"), {"label": "y"}).rejection()

    assert rejection is not None
    assert "cannot set unknown field 'label'" in rejection.reason


@pytest.mark.parametrize("field", ["id", "no_such_field"])
def test_the_id_and_an_unknown_field_are_refused(field: str) -> None:
    rejection = AbcFieldRealization(
        ButtonElement(id="b", label="x"), {field: "y"}
    ).rejection()

    assert rejection is not None
    assert f"cannot set unknown field {field!r}" in rejection.reason


def test_a_field_with_a_plain_setter_is_accepted() -> None:
    element = ButtonElement(id="b", label="x")

    assert AbcFieldRealization(element, {"label": "y"}).rejection() is None
