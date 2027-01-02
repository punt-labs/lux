"""Browse connected Hubs, rooms and their contents in a native Display panel."""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.browser_pane import BrowserPane
from punt_lux.display.browser_rows import BrowserHub, BrowserItem, BrowserRoom
from punt_lux.display.keys.panel_window import PanelWindow

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.theme.lux_theme import LuxTheme
    from punt_lux.display.theme.palette import Palette

__all__ = ["HubBrowser"]


@final
class _Choice[T: BrowserHub | BrowserRoom | BrowserItem]:
    """Keep the same key on refresh, resetting only when its parent changes."""

    __slots__ = ("_key", "_parent", "_reveal", "_rows")
    _rows: tuple[T, ...]
    _key: str | None
    _parent: tuple[str, ...]
    _reveal: bool

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._rows = ()
        self._key = None
        self._parent = ()
        self._reveal = False
        return self

    def _index(self) -> int:
        return next((i for i, row in enumerate(self._rows) if row.key == self._key), 0)

    @property
    def selected(self) -> T | None:
        return self._rows[self._index()] if self._rows else None

    def update(self, rows: tuple[T, ...], parent: tuple[str, ...] = ()) -> None:
        self._rows = rows
        if self._parent != parent:
            self._parent = parent
            self._key = None
        selected = self.selected
        key = selected.key if selected else None
        self._reveal = key != self._key
        self._key = key

    def move(self, ui: Any) -> None:
        if not self._rows:
            return
        key = ui.Key
        last = len(self._rows) - 1
        i = self._index()
        for code, target in (
            (key.up_arrow, i - 1),
            (key.down_arrow, i + 1),
            (key.home, 0),
            (key.end, last),
        ):
            if ui.is_key_pressed(code):
                self._key = self._rows[min(last, max(0, target))].key
                self._reveal = True
                return

    def draw(self, pane: BrowserPane, *, active: bool, empty: str) -> bool:
        ui = pane.ui
        if not self._rows:
            ui.set_cursor_pos((pane.inset, pane.inset))
            ui.text_wrapped(empty)
        clicked = False
        for row in self._rows:
            ui.push_id(str(hash(row.key)))
            try:
                selected = row.key == self._key
                if pane.row(
                    row,
                    selected=selected,
                    active=active,
                    reveal=selected and self._reveal,
                ):
                    self._key = row.key
                    clicked = True
            finally:
                ui.pop_id()
        return clicked


@final
class HubBrowser:
    """Own the panel's local selection and copy only its displayed room details.

    As with PanelWindow, the Display injects the native ImGui module at render time.
    """

    __slots__ = (
        "_column",
        "_copied",
        "_display",
        "_hubs",
        "_items",
        "_read",
        "_rooms",
        "_settling",
        "_theme",
        "_viewport",
        "_window",
    )
    _column: int
    _copied: tuple[str, BrowserRoom] | None
    _display: str
    _hubs: _Choice[BrowserHub]
    _rooms: _Choice[BrowserRoom]
    _items: _Choice[BrowserItem]
    _read: Callable[[], tuple[BrowserHub, ...]]
    _theme: Callable[[], LuxTheme]
    _settling: bool
    _viewport: tuple[float, float, float] | None
    _window: PanelWindow

    def __new__(
        cls, read: Callable[[], tuple[BrowserHub, ...]], theme: Callable[[], LuxTheme]
    ) -> Self:
        self = super().__new__(cls)
        self._read, self._theme = read, theme
        self._window = PanelWindow("Hub connections###hub-connections", has_lists=True)
        self._hubs = _Choice[BrowserHub]()
        self._rooms = _Choice[BrowserRoom]()
        self._items = _Choice[BrowserItem]()
        self._column = 0
        self._viewport = None
        self._settling = False
        self._copied = None
        self._display = "Display  ·  " + socket.gethostname().split(".")[0]
        return self

    def open(self) -> None:
        self._copied = None
        self._window.open()

    @property
    def has_focus(self) -> bool:
        return self._window.has_focus

    @property
    def raised_at(self) -> int:
        return self._window.raised_at

    def take_close(self) -> bool:
        return self._window.take_close()

    def _resize(self, ui: Any) -> None:
        view = ui.get_main_viewport()
        size = (view.size.x, view.size.y, ui.get_font_size())
        changed = size != self._viewport
        # Auto-sized windows pivot on the previous frame's dimensions.
        if changed or self._settling:
            center = (view.pos.x + view.size.x / 2, view.pos.y + view.size.y / 2)
            ui.set_next_window_pos(center, ui.Cond_.always.value, (0.5, 0.5))
        self._settling = changed
        self._viewport = size

    def render(self, imgui: Any) -> None:
        if not self._window.is_open:
            return
        self._resize(imgui)
        p = self._theme().palette
        scale = imgui.get_font_size() / 14
        pad = round(13 * scale)
        imgui.push_style_color(
            imgui.Col_.window_bg, imgui.ImVec4(*p.floating.as_tuple())
        )
        imgui.push_style_color(imgui.Col_.border, imgui.ImVec4(*p.ink.as_tuple()))
        imgui.push_style_var(imgui.StyleVar_.window_padding, (pad, pad))
        imgui.push_style_var(imgui.StyleVar_.item_spacing, (0, round(4 * scale)))
        try:
            self._window.render(
                imgui, imgui.WindowFlags_.no_nav.value, lambda ui: self._paint(ui, p)
            )
        finally:
            imgui.pop_style_var(2)
            imgui.pop_style_color(2)

    def _navigate(self, ui: Any) -> None:
        if not self.has_focus or ui.get_io().key_mods:
            return
        if ui.is_key_pressed(ui.Key.left_arrow):
            self._column = max(0, self._column - 1)
        if ui.is_key_pressed(ui.Key.right_arrow):
            self._column = min(2, self._column + 1)
        if ui.is_key_pressed(ui.Key.tab, repeat=False):
            self._column = (self._column + 1) % 3

    def _paint(self, ui: Any, palette: Palette) -> None:
        self._navigate(ui)
        scale = ui.get_font_size() / 14
        view = ui.get_main_viewport().size
        width = round(max(300, min(734 * scale, view.x - 46 * scale)))
        height = round(max(70 * scale, min(228 * scale, view.y - 166 * scale)))
        pos = ui.get_cursor_screen_pos()
        x, y = pos.x, pos.y
        gap = round(min(20 * scale, width / 35))
        first = round(max(width * 0.19, min(width * 0.26, 133 * scale)))
        middle = round(max(width * 0.30, min(width * 0.36, 190 * scale)))
        last = width - first - middle - 2 * gap
        self._hubs.update(self._read())
        hubs = BrowserPane(ui, palette, first)
        body = y + round(40 * scale)
        hubs.rule((x, y + round(28 * scale)), (x + width, y + round(28 * scale)))
        hubs.header((x, y), "Hub")
        ui.set_cursor_screen_pos((x, body))
        self._child(hubs, 0, height, "No connected Hubs.")
        hub = self._hubs.selected
        rooms = hub.rooms if hub else ()
        self._rooms.update(rooms, (hub.key,) if hub else ())
        room = BrowserPane.rooms(ui, palette, middle, rooms)
        left = x + first + gap
        room.header((left, y), "Room")
        ui.set_cursor_screen_pos((left, body))
        self._child(room, 1, height, "No rooms.")
        chosen = self._rooms.selected
        self._items.update(
            chosen.items if chosen else (),
            (hub.key, chosen.key) if hub and chosen else (),
        )
        contents = BrowserPane(ui, palette, last)
        right = left + middle + gap
        contents.header((right, y), "Contents", self._display)
        ui.set_cursor_screen_pos((right, body))
        self._child(contents, 2, height, "No frames here.")
        for edge in (left, right):
            line = edge - gap / 2
            hubs.rule((line, body), (line, body + height))
        bottom = body + height + round(gap / 2)
        hubs.rule((x, bottom), (x + width, bottom))
        ui.set_cursor_screen_pos((x, bottom + round(gap / 2)))
        self._footer(BrowserPane(ui, palette, width))

    def _child(self, pane: BrowserPane, index: int, height: int, empty: str) -> None:
        ui = pane.ui
        choice = (self._hubs, self._rooms, self._items)[index]
        active = self.has_focus and self._column == index
        if active and not ui.get_io().key_mods:
            choice.move(ui)
        ui.begin_child(
            f"##pane{index}", (pane.width, height), 0, ui.WindowFlags_.no_nav.value
        )
        try:
            if choice.draw(pane, active=active, empty=empty):
                self._column = index
        finally:
            ui.end_child()

    def _footer(self, pane: BrowserPane) -> None:
        ui = pane.ui
        hub = self._hubs.selected
        pos = ui.get_cursor_screen_pos()
        button = round(
            max(109 * pane.unit, ui.calc_text_size("Copy details").x + 2 * pane.inset)
        )
        width = pane.width - button - pane.inset
        summary = hub.summary() if hub else ""
        if (
            hub
            and ui.calc_text_size(summary, wrap_width=width).y > 2 * ui.get_font_size()
        ):
            summary = summary.removeprefix(hub.label + "  ·  ")
        pane.text(
            (pos.x, pos.y + round(6 * pane.unit)), summary, pane.palette.dim, width
        )
        ui.set_cursor_screen_pos((pos.x + pane.width - button, pos.y))
        self._copy_button(pane, button)

    def _copy_button(self, pane: BrowserPane, button: int) -> None:
        ui = pane.ui
        hub, room = self._hubs.selected, self._rooms.selected
        target = (hub.label, room) if hub and room else None
        if target != self._copied:
            self._copied = None
        ui.begin_disabled(target is None)
        try:
            label = "Copied" if self._copied else "Copy details"
            if ui.button(label, (button, round(28 * pane.unit))) and target:
                ui.set_clipboard_text(target[1].details(target[0]))
                self._copied = target
        finally:
            ui.end_disabled()
