"""Lux > Fonts chooses a face and steps a size, for the interface and terminals."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.menus.entries import MenuItem
from punt_lux.display.menus.fonts_menu import FontsMenu
from punt_lux.display.menus.model import Submenu
from punt_lux.display.menus.repeat_item import RepeatItem
from punt_lux.display.typeface import Typeface
from tests.menu_doubles import (
    SEPARATOR,
    FakeImGui,
    MenuLine,
    make_interface_font,
    make_menu_replica,
    make_terminal_font,
)

if TYPE_CHECKING:
    from punt_lux.display.menus.fonts_menu import FontChoice


class _Menu:
    """The Fonts menu, and the submenus that restyle one of its two texts."""

    font: FontChoice

    def __init__(self, title: str) -> None:
        interface, terminal = make_interface_font(), make_terminal_font()
        self.section = FontsMenu(interface, terminal).section
        self.font = interface if title == "Interface" else terminal
        self._title = title

    def submenu(self, title: str) -> Submenu:
        for entry in self.section().entries:
            if isinstance(entry, Submenu) and entry.label == title:
                return entry
        raise LookupError(title)

    def faces(self) -> list[MenuLine]:
        return self._lines(self._title)

    def sizes(self) -> dict[str, MenuLine]:
        return {line.label: line for line in self._lines(f"{self._title} size")}

    def click(self, label: str) -> None:
        for title in (self._title, f"{self._title} size"):
            self.submenu(title).render(FakeImGui((label,)))

    def _lines(self, title: str) -> list[MenuLine]:
        imgui = FakeImGui()
        self.submenu(title).render(imgui)
        return [line for line in imgui.lines if line.path == (title,)]


def _labels(menu: Submenu) -> list[str]:
    return [item.label for entry in menu.entries for item in entry.items()]


@pytest.fixture(params=["Interface", "Terminal"])
def menu(request: pytest.FixtureRequest) -> _Menu:
    return _Menu(request.param)


def test_the_menu_holds_a_face_and_a_size_for_each_text() -> None:
    entries = _Menu("Interface").section().entries

    labels = [e.label if isinstance(e, Submenu) else SEPARATOR for e in entries]
    assert labels == [
        "Interface",
        "Interface size",
        SEPARATOR,
        "Terminal",
        "Terminal size",
    ]


@pytest.mark.parametrize(
    ("title", "faces"),
    [
        ("Interface", ["Inter", "System sans"]),
        ("Terminal", ["JetBrains Mono", "Inconsolata", "System monospace"]),
    ],
)
def test_each_text_has_faces_of_its_own(title: str, faces: list[str]) -> None:
    assert [line.label for line in _Menu(title).faces()] == faces


def test_the_size_in_force_heads_the_steps(menu: _Menu) -> None:
    size = f"{menu.font.points:g} pt"

    assert list(menu.sizes()) == [size, "Larger", "Smaller", SEPARATOR, "Reset"]


def test_the_lux_menu_has_fonts_and_no_font_steps_of_its_own() -> None:
    imgui = FakeImGui()
    make_menu_replica().render_bar(imgui)
    names = [line.label for line in imgui.lines if line.path == ("Lux",)]

    assert names == ["Settings", "Fonts", SEPARATOR, "Quit"]


def test_only_the_face_in_force_is_marked(menu: _Menu) -> None:
    menu.font.choose_face("system")

    marked = [line.label for line in menu.faces() if line.checked]

    assert marked == [menu.font.faces[-1].title]


@pytest.mark.parametrize(("label", "step"), [("Larger", 1.0), ("Smaller", -1.0)])
def test_a_step_is_one_point(menu: _Menu, label: str, step: float) -> None:
    before = menu.font.points

    menu.click(label)

    assert menu.font.points == before + step


def test_reset_gives_the_default_back_and_is_dim_there(menu: _Menu) -> None:
    default = menu.font.points
    assert menu.sizes()["Reset"].enabled is False
    menu.font.grow()
    assert menu.sizes()["Reset"].enabled is True

    menu.click("Reset")

    assert menu.font.points == default


def test_a_step_past_either_end_is_dim(menu: _Menu) -> None:
    while menu.font.can_grow:
        menu.font.grow()
    lines = menu.sizes()
    assert (lines["Larger"].enabled, lines["Smaller"].enabled) == (False, True)
    while menu.font.can_shrink:
        menu.font.shrink()
    lines = menu.sizes()
    assert (lines["Larger"].enabled, lines["Smaller"].enabled) == (True, False)


def test_restyling_one_text_leaves_the_other_alone() -> None:
    menu = _Menu("Terminal")
    interface = _labels(menu.submenu("Interface size"))

    menu.click("Larger")
    menu.click("Inconsolata")

    assert menu.font.face == "inconsolata"
    assert _labels(menu.submenu("Interface size")) == interface


def test_a_size_step_leaves_the_menu_open_for_the_next_one() -> None:
    clicked: list[str] = []
    item = RepeatItem(MenuItem("Larger", lambda: clicked.append("larger")))
    imgui = FakeImGui(("Larger",))

    activated = item.render(imgui)

    assert (clicked, activated) == (["larger"], False)
    assert imgui.item_flags == []  # popped again


def test_choosing_a_face_takes_it_on(
    menu: _Menu, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A face the machine lacks cannot be clicked, and not every Linux has one.
    monkeypatch.setattr(Typeface, "is_installed", True)

    menu.click(menu.font.faces[-1].title)

    assert menu.font.face == "system"
