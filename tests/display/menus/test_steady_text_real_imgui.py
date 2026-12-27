"""An open menu keeps its size and place while the text around it grows."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, final

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.menus.fonts_menu import FontsMenu
from punt_lux.display.menus.model import MenuModel, Submenu
from punt_lux.display.replica.menu_surfaces import MenuSurfaces
from punt_lux.display.theme.scale import Scale
from punt_lux.display.window_settings import WindowSettings

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.interface_font import InterfaceFont

type _Rect = tuple[float, float, float, float]
type _Where = Literal["bar", "world"]


@final
class _Desk:
    """Lux > Fonts in the bar and the World panel, over real ImGui and a mouse."""

    font: InterfaceFont
    lines: dict[str, _Rect]  # where each line was last drawn, by its label
    _settings: WindowSettings
    _surfaces: MenuSurfaces

    def __new__(cls, monkeypatch: pytest.MonkeyPatch) -> Self:
        self = super().__new__(cls)
        self._settings = WindowSettings()
        self._settings.restyle()
        self.font = self._settings.interface_font
        self.lines = {}
        fonts = FontsMenu(self.font, self._settings.terminal_font)
        self._surfaces = MenuSurfaces(
            menu_model=lambda: MenuModel([Submenu("Lux", [fonts.section()])])
        )
        begin_menu, menu_item = imgui.begin_menu, imgui.menu_item

        def spy_menu(label: str) -> bool:
            opened = begin_menu(label)
            if not opened:  # an open one has already begun its popup
                self._note(label)
            return opened

        def spy_item(
            label: str, shortcut: str, selected: bool, enabled: bool
        ) -> tuple[bool, bool]:
            result = menu_item(label, shortcut, selected, enabled)
            self._note(label)
            return result

        monkeypatch.setattr(imgui, "begin_menu", spy_menu)
        monkeypatch.setattr(imgui, "menu_item", spy_item)
        return self

    def _note(self, label: str) -> None:
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        self.lines[label] = (low.x, low.y, high.x, high.y)

    def start_at(self, points: float) -> None:
        """Take on a size as the person's saved one."""
        self.font._size.choose(points)
        self.paint(3)

    def paint(self, frames: int = 1) -> None:
        for _ in range(frames):
            self.font.follow()
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            self._settings.hold_sizes(imgui.get_style())
            self._surfaces.render_bar(imgui)
            self._surfaces.render_world_panel(imgui)
            imgui.render()

    def click(self) -> None:
        """Click where the pointer is."""
        io = imgui.get_io()
        io.add_mouse_button_event(0, True)
        self.paint(2)
        io.add_mouse_button_event(0, False)
        self.paint(3)

    def point_at(self, label: str) -> None:
        left, top, right, bottom = self.lines[label]
        imgui.get_io().add_mouse_pos_event((left + right) / 2, (top + bottom) / 2)
        self.paint(3)

    def open_sizes(self, where: _Where) -> None:
        """Open Lux, Fonts and Interface size from the bar or the World panel."""
        if where == "world":
            self._surfaces._panel._placement.open_at((100.0, 300.0))
            self._surfaces._panel._open = True
            self.paint(5)
        for label in ("Lux" if where == "bar" else "Lux##world", "Fonts"):
            self.point_at(label)
            self.click()
        self.point_at("Interface size")
        self.click()

    @staticmethod
    def bar_height() -> float:
        return imgui.get_main_viewport().work_pos.y


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Desk]:
    monkeypatch.setattr(FontLoader, "size", FontLoader.size)  # put back afterwards
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(1200, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default_vector()
    made = _Desk(monkeypatch)
    made.paint(3)
    yield made
    Scale.follow(imgui.get_style())
    imgui.destroy_context(context)


@pytest.mark.parametrize("start", [13.0, 10.5])
@pytest.mark.parametrize("where", ["bar", "world"])
@pytest.mark.parametrize(("label", "step"), [("Larger", 1.0), ("Smaller", -1.0)])
def test_every_click_of_a_still_pointer_counts_until_the_limit(
    desk: _Desk, start: float, where: _Where, label: str, step: float
) -> None:
    desk.start_at(start)
    desk.open_sizes(where)
    desk.point_at(label)
    places = dict(desk.lines)

    trail = []
    for _ in range(18):  # past either limit from either start
        desk.click()
        trail.append(desk.font.points)
        for line in ("Fonts", "Interface size", label):
            assert desk.lines[line] == places[line]

    wanted = [start + step * n for n in range(1, 19)]
    allowed = [points for points in wanted if 7.0 <= points <= 24.0]
    assert trail == allowed + [allowed[-1]] * (len(trail) - len(allowed))


def test_what_is_drawn_after_an_open_menu_has_the_new_spacing(desk: _Desk) -> None:
    desk.open_sizes("bar")
    desk.point_at("Larger")
    for _ in range(8):
        desk.click()

    imgui.get_io().delta_time = 1 / 60
    imgui.new_frame()
    desk._settings.hold_sizes(imgui.get_style())
    wanted = imgui.get_style().item_spacing.x
    desk._surfaces.render_bar(imgui)
    after = imgui.get_style().item_spacing.x
    imgui.render()

    assert after == wanted == Scale.px(6.0) > 6.0


def test_the_menus_take_the_new_size_once_they_close(desk: _Desk) -> None:
    before = desk.bar_height()
    desk.open_sizes("bar")
    desk.point_at("Larger")
    for _ in range(3):
        desk.click()
    assert desk.bar_height() == before

    imgui.get_io().add_mouse_pos_event(1100.0, 700.0)
    desk.click()

    assert desk.bar_height() == pytest.approx(before * desk.font.scale, abs=1.0)
