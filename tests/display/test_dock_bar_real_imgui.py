"""The dock bar's keyboard focus and window stacking, through real ImGui."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Self, final

import pytest
from imgui_bundle import imgui

from punt_lux.display.dock_bar import DockBar
from punt_lux.display.layout_driver import LayoutDriver
from punt_lux.display.menus.model import MenuModel
from punt_lux.display.menus.projections import WorldPanel
from punt_lux.display.tiling.tile_layout import TileLayout
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from punt_lux.display.replica import Frame
    from punt_lux.display.tiling.name_editing import NameEditing
    from punt_lux.display.tiling.room import RoomEntry
    from punt_lux.display.tiling.tile_action import LayoutAction

_TABLE = HubScopedKey(HubId.stub(), "table")
_TERMINAL = HubScopedKey(HubId.stub(), "terminal")
# Never asked: no frame is docked, so the bar labels no pill.
_ADDRESSING: Any = None
_BLANK = (700.0, 685.0)
_CURRENT_CHIP = (20.0, 685.0)


class _Port:
    """A terminal reads keys; a table does not."""

    def accepts_keys(self, frame: HubScopedKey) -> bool:
        return frame == _TERMINAL

    def can_end(self, frame: HubScopedKey) -> bool:
        return False

    def initial_room(self, frame: HubScopedKey) -> None:
        return None

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        return ()

    def holds_terminal(self, frame: HubScopedKey) -> bool:
        """These tests' frames are terminals: each takes the keys as it arrives."""
        return True

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        return False

    def terminal_of(self, frame: HubScopedKey) -> None:
        """No fake frame is a terminal."""

    def rename(self, terminal: HubScopedKey, label: str, answer: object) -> None:
        """Nothing is renamed here."""

    def retitle(self, frame: HubScopedKey, title: str) -> None:
        """No fake frame is retitled."""

    def end(self, frame: HubScopedKey) -> None:
        raise AssertionError(frame)

    def dock(self, frame: HubScopedKey) -> None:
        raise AssertionError(frame)


@final
class _Screen:
    """Paint tiles and the dock bar in a headless ImGui, one pass at a time."""

    _frames: tuple[HubScopedKey, ...]
    _layout: TileLayout
    _driver: LayoutDriver
    _focused: str
    __slots__ = ("_driver", "_focused", "_frames", "_layout")

    def __new__(cls, *frames: HubScopedKey) -> Self:
        self = super().__new__(cls)
        self._frames = frames
        self._layout = TileLayout(_Port())
        self._driver = LayoutDriver(self._layout)
        self._focused = ""
        return self

    @property
    def focused(self) -> str:
        return self._focused

    def paint(self, *, floating: bool = False, popup: bool = False) -> None:
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        self._focused = ""
        self._layout.sync(self._frames, Rect(0, 30, 1000, 640))
        target = self._driver.focus_for(imgui)
        for key in self._frames:
            r = self._layout.placement(key).rect
            imgui.set_next_window_pos((r.x, r.y))
            imgui.set_next_window_size((r.width, r.height))
            if key == target:
                imgui.set_next_window_focus()
            flags = imgui.WindowFlags_
            imgui.begin(key.local, None, flags.no_title_bar.value | flags.no_move.value)
            if imgui.is_window_focused():
                self._focused = key.local
            imgui.end()
        if floating:
            imgui.set_next_window_pos((300, 640))
            imgui.set_next_window_size((300, 100))
            imgui.set_next_window_focus()
            imgui.begin("float")
            imgui.end()
        if popup:
            imgui.open_popup("menu")
            imgui.set_next_window_pos((600, 620))
            if imgui.begin_popup("menu"):
                imgui.text("item")
                imgui.end_popup()
        scenes: Any = SimpleNamespace(docked_frames=list)
        DockBar(scenes).render(imgui, _ADDRESSING, self)
        imgui.render()

    def settle(self, *, floating: bool = False, popup: bool = False) -> None:
        for _ in range(8):
            self.paint(floating=floating, popup=popup)

    def click(self, at: tuple[float, float]) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(*at)
        self.paint()
        io.add_mouse_button_event(0, True)
        self.paint()
        io.add_mouse_button_event(0, False)
        self.settle()

    # -- what the dock bar asks of its Rooms ----------------------------------

    def room_entries(self) -> tuple[RoomEntry, ...]:
        return self._layout.rooms.entries()

    def apply(self, action: LayoutAction) -> None:
        self._layout.apply(action)

    @property
    def editing(self) -> NameEditing:
        return self._layout.editing

    def reclaim_focus(self) -> None:
        self._driver.reclaim()

    def dock_order(self, docked: Sequence[Frame]) -> list[Frame]:
        return list(docked)


@pytest.fixture(autouse=True)
def context() -> Iterator[None]:
    created = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(1000, 700)
    io.set_ini_filename("")
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context(created)


@pytest.mark.parametrize(
    ("frames", "at", "typing_goes_to"),
    [
        ((_TABLE, _TERMINAL), _BLANK, "terminal"),
        ((_TABLE, _TERMINAL), _CURRENT_CHIP, "terminal"),
        ((_TERMINAL, _TABLE), _CURRENT_CHIP, "terminal"),
        ((_TABLE,), _BLANK, "table"),
        ((_TABLE,), _CURRENT_CHIP, "table"),
    ],
)
def test_a_click_in_the_bar_leaves_typing_where_it_was(
    frames: tuple[HubScopedKey, ...],
    at: tuple[float, float],
    typing_goes_to: str,
) -> None:
    screen = _Screen(*frames)
    screen.settle()

    screen.click(at)

    assert screen.focused == typing_goes_to


def _order(*names: str) -> list[str]:
    """Return ``names`` back to front, as ImGui draws them."""
    context: Any = imgui.get_current_context()
    drawn = [w.name for w in context.windows]
    return sorted(names, key=lambda n: next(i for i, w in enumerate(drawn) if n in w))


def test_the_bar_stays_above_a_floating_frame_dragged_over_it() -> None:
    screen = _Screen(_TABLE)

    screen.settle(floating=True)

    assert _order("##dock_bar", "float") == ["float", "##dock_bar"]


def test_a_popup_stays_above_the_bar() -> None:
    screen = _Screen(_TABLE)

    screen.settle()
    screen.settle(popup=True)

    assert _order("##dock_bar", "##Popup") == ["##dock_bar", "##Popup"]


def test_the_world_panel_stays_above_the_bar() -> None:
    screen = _Screen(_TABLE)
    screen.settle()
    panel = WorldPanel()
    scenes: Any = SimpleNamespace(docked_frames=list)

    def paint() -> None:
        imgui.new_frame()
        imgui.set_next_window_pos((0, 0))
        imgui.set_next_window_size((1000, 700))
        flags = imgui.WindowFlags_.no_bring_to_front_on_focus.value
        imgui.begin("background", None, flags)
        panel.check_background_click(imgui)
        imgui.end()
        DockBar(scenes).render(imgui, _ADDRESSING, screen)
        panel.render(imgui, lambda: MenuModel([]))
        imgui.render()

    io = imgui.get_io()
    io.add_mouse_pos_event(900, 600)
    paint()
    paint()
    io.add_mouse_button_event(0, True)
    paint()
    io.add_mouse_button_event(0, False)
    for _ in range(4):
        paint()

    assert _order("##dock_bar", "world_panel") == ["##dock_bar", "world_panel"]
