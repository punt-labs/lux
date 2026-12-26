"""The World panel stays between the menu bar and the dock bar, through real ImGui."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

import pytest
from imgui_bundle import imgui

from punt_lux.display.dock_bar import DockBar
from punt_lux.display.menus.model import MenuModel, Submenu
from punt_lux.display.menus.projections import WorldPanel

if TYPE_CHECKING:
    from collections.abc import Iterator

_WIDTH, _HEIGHT, _MENU_BAR = 1000.0, 700.0, 20.0
_BOTTOM = _HEIGHT - DockBar.height()


@final
class _Desk:
    """A background to click and the World panel over it, one pass at a time."""

    _panel: WorldPanel
    _sections: int
    _rect: tuple[float, float, float, float]
    __slots__ = ("_panel", "_rect", "_sections")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._panel = WorldPanel()
        self._sections = 3
        self._rect = (0.0, 0.0, 0.0, 0.0)
        return self

    @property
    def rect(self) -> tuple[float, float, float, float]:
        """Return the panel's left, top, right and bottom."""
        return self._rect

    def paint(self) -> None:
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos((0, _MENU_BAR))
        imgui.set_next_window_size((_WIDTH, _HEIGHT - _MENU_BAR))
        imgui.begin(
            "background",
            None,
            imgui.WindowFlags_.no_bring_to_front_on_focus.value
            | imgui.WindowFlags_.no_move.value,
        )
        self._panel.check_background_click(imgui)
        imgui.end()
        menus = [Submenu(f"Menu {i}", ()) for i in range(self._sections)]
        self._panel.render(imgui, lambda: MenuModel(menus))
        window: Any = imgui.internal.find_window_by_name("World###world_panel")
        if window is not None:
            left, top = window.pos.x, window.pos.y
            self._rect = (left, top, left + window.size.x, top + window.size.y)
        imgui.render()

    def settle(self) -> None:
        for _ in range(6):
            self.paint()

    def click(self, at: tuple[float, float]) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(*at)
        self.paint()
        io.add_mouse_button_event(0, True)
        self.paint()
        io.add_mouse_button_event(0, False)
        self.settle()

    def drag(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(*start)
        self.paint()
        io.add_mouse_button_event(0, True)
        self.paint()
        for step in (0.5, 1.0):
            io.add_mouse_pos_event(
                start[0] + (end[0] - start[0]) * step,
                start[1] + (end[1] - start[1]) * step,
            )
            self.paint()
        io.add_mouse_button_event(0, False)
        self.settle()

    def grow(self, sections: int) -> None:
        self._sections = sections
        self.settle()


@pytest.fixture(autouse=True)
def context() -> Iterator[None]:
    created = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(_WIDTH, _HEIGHT)
    io.set_ini_filename("")
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context(created)


@pytest.mark.parametrize("at", [(500.0, 660.0), (990.0, 300.0), (990.0, 660.0)])
def test_a_click_near_an_edge_opens_the_whole_panel_on_screen(
    at: tuple[float, float],
) -> None:
    desk = _Desk()
    desk.settle()

    desk.click(at)

    _, _, right, bottom = desk.rect
    assert (right <= _WIDTH, bottom <= _BOTTOM) == (True, True)


def test_a_panel_that_grows_stays_on_screen() -> None:
    desk = _Desk()
    desk.settle()
    desk.click((300.0, 500.0))

    desk.grow(14)

    assert desk.rect[3] <= _BOTTOM


def test_a_panel_the_user_dragged_stays_where_it_was_put() -> None:
    desk = _Desk()
    desk.settle()
    desk.click((300.0, 300.0))
    left, top, _, _ = desk.rect

    desk.drag((left + 40, top + 8), (left + 40, 668.0))

    assert desk.rect[1] > 600.0
