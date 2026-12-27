"""An open menu keeps its size and place while the text around it grows."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.menus.fonts_menu import FontsMenu
from punt_lux.display.menus.model import MenuModel, Submenu
from punt_lux.display.replica.menu_surfaces import MenuSurfaces
from punt_lux.display.theme.scale import Scale
from tests.menu_doubles import make_interface_font

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.interface_font import InterfaceFont

type _Point = tuple[float, float]

# From a dropped menu's top to its first row's middle, and between two rows.
_FIRST, _ROW = 19.0, 27.0


@final
class _Desk:
    """The menu bar over real ImGui, holding Lux > Fonts, one frame at a time."""

    font: InterfaceFont
    _surfaces: MenuSurfaces

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.font = make_interface_font()
        self._surfaces = MenuSurfaces(
            menu_model=lambda: MenuModel(
                [Submenu("Lux", [FontsMenu(self.font).section()])]
            )
        )
        return self

    def paint(self, frames: int = 1) -> None:
        for _ in range(frames):
            self.font.follow()
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            Scale.follow(imgui.get_style(), self.font.scale)
            self._surfaces.render_bar(imgui)
            imgui.render()

    def click(self, at: _Point) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(*at)
        self.paint(3)
        io.add_mouse_button_event(0, True)
        self.paint(2)
        io.add_mouse_button_event(0, False)
        self.paint(3)

    def open_sizes(self) -> None:
        """Open Lux, Fonts and Interface size with the mouse."""
        self.click((30.0, 15.0))
        self.click(self.row(0, 0))
        self.click(self.row(1, 1))

    def row(self, menu: int, number: int) -> _Point:
        """Return the middle of line ``number`` of the open menu ``menu`` deep."""
        left, top, _, _ = self.popup(menu)
        return left + 60.0, top + _FIRST + _ROW * number

    @staticmethod
    def popup(menu: int) -> tuple[float, float, float, float]:
        window: Any = imgui.internal.find_window_by_name(f"###Menu_{menu:02d}")
        return window.pos.x, window.pos.y, window.size.x, window.size.y

    @staticmethod
    def bar_height() -> float:
        return imgui.get_main_viewport().work_pos.y


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Desk]:
    monkeypatch.setattr(FontLoader, "size", FontLoader.size)  # put back afterwards
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(1000, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.fonts.add_font_default_vector()
    made = _Desk()
    made.paint(3)
    yield made
    Scale.follow(imgui.get_style())
    imgui.destroy_context(context)


@pytest.mark.parametrize(("line", "step"), [(1, 1.0), (2, -1.0)])
def test_three_clicks_on_one_spot_are_three_steps(
    desk: _Desk, line: int, step: float
) -> None:
    desk.open_sizes()
    spot, before, place = desk.row(2, line), desk.font.points, desk.popup(2)

    for _ in range(3):
        desk.click(spot)

    assert desk.font.points == before + 3 * step
    assert desk.popup(2) == place


def test_the_menus_take_the_new_size_once_they_close(desk: _Desk) -> None:
    desk.open_sizes()
    before = desk.bar_height()
    for _ in range(3):
        desk.click(desk.row(2, 1))
    assert desk.bar_height() == before

    desk.click((900.0, 600.0))

    assert desk.bar_height() == pytest.approx(before * desk.font.scale, abs=1.0)
