"""SettledTitles: the titles of one arrival, looked up without a fallback."""

from __future__ import annotations

import pytest

from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.replica.settled_titles import SettledTitles
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import checked_menu, wire_menu


def _top(title: str) -> WireMenu:
    return checked_menu(wire_menu("Projects", [wire_menu(title, [], host="mac")]))


def test_a_known_submenu_reads_its_settled_title() -> None:
    hub = HubId("h", 1)

    titles = SettledTitles({(hub, "lux", "mac"): "lux (2)"})

    assert list(titles.of(hub, _top("lux"))) == ["lux (2)"]


def test_a_submenu_the_arrival_never_saw_is_an_error_not_its_raw_label() -> None:
    titles = SettledTitles({})

    with pytest.raises(KeyError):
        list(titles.of(HubId("h", 1), _top("lux")))
