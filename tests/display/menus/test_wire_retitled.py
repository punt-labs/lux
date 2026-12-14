"""WireMenu.retitled: titles and submenus pair up exactly, or it is an error."""

from __future__ import annotations

import pytest

from punt_lux.display.menus.wire import WireMenu
from tests.menu_doubles import checked_menu, wire_menu


def _top(*titles: str) -> WireMenu:
    return checked_menu(
        wire_menu("Projects", [wire_menu(t, [], host="m") for t in titles])
    )


def _labels(menu: WireMenu) -> list[str]:
    return [e.label for e in menu.entries if isinstance(e, WireMenu)]


def test_fewer_titles_than_submenus_is_an_error() -> None:
    with pytest.raises(ValueError, match="fewer titles"):
        _top("a", "b").retitled(iter(["x"]))


def test_more_titles_than_submenus_is_an_error() -> None:
    with pytest.raises(ValueError, match="more titles"):
        _top("a").retitled(iter(["x", "y"]))


def test_matching_titles_replace_each_submenu_label() -> None:
    assert _labels(_top("a", "b").retitled(iter(["x", "y"]))) == ["x", "y"]
