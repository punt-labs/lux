"""A Projects submenu's declared project and base are read strictly."""

from __future__ import annotations

import pytest

from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.menus.wire_field import WireField
from tests.menu_doubles import wire_menu


def _read(**fields: object) -> WireMenu:
    payload = wire_menu("lux", [])
    payload.update(fields)
    return WireMenu.of_payload(payload, field=WireField("callback_menus.0"))


@pytest.mark.parametrize("field", ["project", "base"])
@pytest.mark.parametrize("value", [5, ["a"], None, True])
def test_a_project_or_base_that_is_not_a_string_is_rejected(
    field: str, value: object
) -> None:
    fields: dict[str, object] = {"project": "p", "base": "b", field: value}

    with pytest.raises(ValueError, match=field):
        _read(**fields)


def test_a_project_without_a_base_is_rejected() -> None:
    with pytest.raises(ValueError, match="base"):
        _read(project="checkout\x1fmac\x1f/w/lux")


def test_neither_field_is_a_menu_that_declares_no_project() -> None:
    assert _read().base == "lux"


def test_both_fields_are_read() -> None:
    menu = _read(project="checkout\x1fmac\x1f/w/lux", base="lux (x)")

    assert menu.base == "lux (x)"
