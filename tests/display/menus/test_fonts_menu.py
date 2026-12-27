"""Lux > Fonts chooses the interface face and steps its size."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.menus.entries import MenuItem
from punt_lux.display.menus.fonts_menu import FontsMenu
from punt_lux.display.menus.model import Submenu
from punt_lux.display.menus.repeat_item import RepeatItem
from punt_lux.display.settings import INTERFACE_SIZE
from tests.menu_doubles import (
    SEPARATOR,
    FakeImGui,
    make_interface_font,
    make_menu_replica,
)

if TYPE_CHECKING:
    from punt_lux.display.interface_font import InterfaceFont
    from punt_lux.display.menus.entries import MenuEntry

_DEFAULT = INTERFACE_SIZE.default


def _click(font: InterfaceFont, label: str) -> None:
    FontsMenu(font).section().render(FakeImGui((label,)))


def _submenu(menu: Submenu, label: str) -> Submenu:
    for entry in menu.entries:
        if isinstance(entry, Submenu) and entry.label == label:
            return entry
    raise LookupError(label)


def _labels(entries: tuple[MenuEntry, ...]) -> list[str]:
    return [item.label for entry in entries for item in entry.items()]


def _enabled(font: InterfaceFont, label: str) -> bool:
    imgui = FakeImGui()
    FontsMenu(font).section().render(imgui)
    [line] = [line for line in imgui.lines if line.label == label]
    return line.enabled


def test_the_menu_holds_the_interface_face_and_size() -> None:
    section = FontsMenu(make_interface_font()).section()

    assert section.label == "Fonts"
    assert _labels(_submenu(section, "Interface").entries) == ["Inter", "System sans"]
    assert _labels(_submenu(section, "Interface size").entries) == [
        f"{_DEFAULT:g} pt",
        "Larger",
        "Smaller",
        "Reset",
    ]


def test_the_lux_menu_has_fonts_and_no_font_steps_of_its_own() -> None:
    imgui = FakeImGui()
    make_menu_replica().render_bar(imgui)
    names = [line.label for line in imgui.lines if line.path == ("Lux",)]

    assert names == ["Settings", "Fonts", SEPARATOR, "Quit"]


def test_only_the_face_in_force_is_marked() -> None:
    font = make_interface_font()
    font.choose_face("system")
    imgui = FakeImGui()

    FontsMenu(font).section().render(imgui)

    marked = [line.label for line in imgui.lines if line.checked]
    assert marked == ["System sans"]


@pytest.mark.parametrize(
    ("label", "points"), [("Larger", _DEFAULT + 1.0), ("Smaller", _DEFAULT - 1.0)]
)
def test_a_step_is_one_point(label: str, points: float) -> None:
    font = make_interface_font()

    _click(font, label)

    assert font.points == points


def test_reset_gives_the_default_back_and_is_dim_there() -> None:
    font = make_interface_font()
    assert _enabled(font, "Reset") is False
    font.grow()
    assert _enabled(font, "Reset") is True

    _click(font, "Reset")

    assert font.points == _DEFAULT


def test_a_step_past_either_end_is_dim() -> None:
    font = make_interface_font()
    while font.can_grow:
        font.grow()
    assert (_enabled(font, "Larger"), _enabled(font, "Smaller")) == (False, True)
    while font.can_shrink:
        font.shrink()
    assert (_enabled(font, "Larger"), _enabled(font, "Smaller")) == (True, False)


def test_a_size_step_leaves_the_menu_open_for_the_next_one() -> None:
    clicked: list[str] = []
    item = RepeatItem(MenuItem("Larger", lambda: clicked.append("larger")))
    imgui = FakeImGui(("Larger",))

    activated = item.render(imgui)

    assert (clicked, activated) == (["larger"], False)
    assert imgui.item_flags == []  # popped again


def test_choosing_a_face_takes_it_on() -> None:
    font = make_interface_font()

    _click(font, "System sans")

    assert font.face == "system"
