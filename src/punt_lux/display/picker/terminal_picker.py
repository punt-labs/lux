"""TerminalPicker -- the panel that starts a terminal on a chosen host."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, Self, final

from punt_lux.display.keys.panel_window import PanelWindow
from punt_lux.display.picker.picker_selection import PickerSelection
from punt_lux.display.picker.picker_view import PickerView
from punt_lux.display.picker.terminal_catalogue import TerminalCatalogue

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.menus.model import Submenu
    from punt_lux.display.menus.wire import WireMenu
    from punt_lux.display.picker.picker_view import RowClick
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["SelectedFrame", "TerminalMenus", "TerminalPicker"]


class TerminalMenus(Protocol):
    """The menus the Hubs sent: the tree to list, and its clickable form."""

    @property
    def callback_menus(self) -> tuple[WireMenu, ...]:
        """Return the composed tree, the same tuple until a Hub changes it."""
        ...

    def hub_sections(self) -> Sequence[Submenu]:
        """Return the Hub menus decoded for their clicks."""
        ...


class SelectedFrame(Protocol):
    """Which frame is selected."""

    @property
    def selected(self) -> HubScopedKey | None:  # PY-TS-14 OK: nothing may be selected
        """Return the selected frame."""
        ...


@final
class TerminalPicker:
    """A floating list of hosts and launchers, driven by keys or the mouse.

    It lists what the Hub menus hold now and starts one by firing that menu item,
    so it keeps no list of its own. Having started one, it stays until the key or
    button that asked is up, so the frame underneath never reads the rest of the
    press.
    """

    _menus: TerminalMenus
    _frames: SelectedFrame
    _window: PanelWindow
    _view: PickerView
    _selection: PickerSelection
    _seen: tuple[WireMenu, ...]
    _is_started: bool
    __slots__ = (
        "_frames",
        "_is_started",
        "_menus",
        "_seen",
        "_selection",
        "_view",
        "_window",
    )

    def __new__(cls, menus: TerminalMenus, frames: SelectedFrame) -> Self:
        self = super().__new__(cls)
        self._menus = menus
        self._frames = frames
        self._window = PanelWindow("New terminal###new-terminal", has_lists=True)
        self._view = PickerView()
        self._selection = PickerSelection()
        self._seen = ()
        self._is_started = False
        return self

    @property
    def is_open(self) -> bool:
        """Return whether the panel is showing."""
        return self._window.is_open

    @property
    def is_awaiting_release(self) -> bool:
        """Return whether a terminal was started and the panel has yet to go."""
        return self.is_open and self._is_started

    def toggle(self) -> None:
        """Open the panel on the selected frame's host, or shut it.

        With no host to list there is no panel to open.
        """
        if self._window.is_open:
            self._window.close()
            return
        self._seen = self._menus.callback_menus
        catalogue = TerminalCatalogue.read(self._seen)
        if not catalogue.hosts:
            return
        selected = self._frames.selected
        self._selection.begin(
            catalogue,
            "" if selected is None else selected.hub.hostname,
        )
        self._is_started = False
        self._window.open()

    @property
    def has_focus(self) -> bool:
        """Return whether the panel reads the keyboard."""
        return self._window.has_focus

    @property
    def raised_at(self) -> int:
        """Return when the panel was last opened or clicked."""
        return self._window.raised_at

    def take_close(self) -> bool:
        """Shut the panel and return True if it has focus; else leave it and say no."""
        return self._window.take_close()

    def render(self, imgui: Any) -> None:
        """Draw the panel while it is open and act on what the user did in it."""
        if self.is_open:
            self._follow_menus()
            if not self._selection.hosts:
                self._window.close()
        flags = int(imgui.WindowFlags_.no_nav_inputs.value) if self.is_open else 0
        self._window.render(imgui, flags, self._paint)

    def _paint(self, imgui: Any) -> None:
        if self._is_started and not self._is_held(imgui):
            self._window.close()
        focused = self._window.has_focus
        moved = focused and self._read_keys(imgui)
        clicks = self._view.paint(imgui, self._selection, reveal=moved, focused=focused)
        for click in clicks:
            if click.column == "host":
                self._selection.pick_host(click.index)
            else:
                self._click_launcher(click)

    def _click_launcher(self, click: RowClick) -> None:
        """Pick the row; a double click starts only what was already picked."""
        was_picked = self._selection.launcher_index == click.index
        self._selection.pick_launcher(click.index)
        if click.is_double and was_picked:
            self._start()

    def _follow_menus(self) -> None:
        """List the menus again when a Hub has changed them."""
        menus = self._menus.callback_menus
        if menus is not self._seen:
            self._seen = menus
            self._selection.refresh(TerminalCatalogue.read(menus))

    def _read_keys(self, imgui: Any) -> bool:
        """Act on a plain key press; return whether the choice may have moved."""
        io = imgui.get_io()
        if self._is_started or io.key_ctrl or io.key_alt or io.key_shift:
            return False
        key = imgui.Key
        if any(imgui.is_key_pressed(k, repeat=False) for k in self._enters(imgui)):
            self._start()
            return False
        if imgui.is_key_pressed(key.tab, repeat=False):
            self._selection.switch()
            return True
        if imgui.is_key_pressed(key.left_arrow):
            self._selection.turn_to("host")
        if imgui.is_key_pressed(key.right_arrow):
            self._selection.turn_to("launcher")
        step = int(imgui.is_key_pressed(key.down_arrow)) - int(
            imgui.is_key_pressed(key.up_arrow)
        )
        self._selection.move(step)
        return bool(step)

    def _start(self) -> None:
        """Fire the chosen launcher's menu item, once."""
        if self._is_started or self._selection.launcher_index is None:
            return
        wanted = self._selection.chosen.item_key
        for section in self._menus.hub_sections():
            for item in section.items():
                if item.key == wanted:
                    self._is_started = True
                    item.activate()
                    return
        msg = f"the menus list no item {wanted!r}"
        raise LookupError(msg)

    @staticmethod
    def _enters(imgui: Any) -> tuple[Any, Any]:  # Any: imgui_bundle is untyped
        """Return the keys that mean Return: the main one and the number pad's."""
        return imgui.Key.enter, imgui.Key.keypad_enter

    def _is_held(self, imgui: Any) -> bool:
        """Return whether Return or the left button is still down."""
        return bool(
            any(imgui.is_key_down(k) for k in self._enters(imgui))
            or imgui.is_mouse_down(imgui.MouseButton_.left)
        )
