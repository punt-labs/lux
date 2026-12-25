"""The real Display under real ImGui, driven by ImGui's own input queue."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.wire.model import TextElement
from punt_lux.wire.model.identity import HubId
from tests.display.real_imgui_popups import RealImguiPopups
from tests.display_picker.menus import HUB

if TYPE_CHECKING:
    import pytest

__all__ = ["PickerDisplay"]

_TITLE = "###new-terminal"


@final
class PickerDisplay:
    """One Display with the menus a Hub sent it, and what it sends back."""

    _display: RealImguiPopups
    __slots__ = ("_display",)

    def __new__(cls, monkeypatch: pytest.MonkeyPatch) -> Self:
        self = super().__new__(cls)
        self._display = RealImguiPopups(monkeypatch)
        return self

    @property
    def screen(self) -> RealImguiPopups:
        """Return the underlying display, for frames and scenes."""
        return self._display

    def menus(self, payloads: list[object]) -> None:
        """Take the Services menu as a Hub pushes it."""
        self._display._server._menus.replace_callback_menus(payloads, HUB)
        self._display.frames(2)

    def frame_on(self, hostname: str) -> None:
        """Show one frame owned by the Hub on ``hostname``."""
        note = TextElement(id="note", content="x")
        self._display._push("f", note, hub=HubId(hostname, 1))
        self._display.frames(3)

    def hold(self, *keys: imgui.Key, down: bool) -> None:
        """Press or release ``keys`` and let a frame pass."""
        for key in keys:
            imgui.get_io().add_key_event(key, down)
        self._display.frames(2)

    def press(self, *keys: imgui.Key) -> None:
        """Press and release ``keys`` together."""
        self.hold(*keys, down=True)
        self.hold(*keys, down=False)

    def open(self) -> None:
        """Press the panel's chord."""
        self.press(*self.chord())
        self._display.frames(3)

    @staticmethod
    def chord() -> tuple[imgui.Key, ...]:
        """Return the keys of the panel's chord on this platform."""
        key = imgui.Key
        if imgui.get_io().config_mac_osx_behaviors:
            return (key.mod_super, key.mod_alt, key.enter)
        return (key.mod_ctrl, key.mod_shift, key.mod_alt, key.enter)

    @property
    def is_open(self) -> bool:
        """Return whether the panel was drawn in the last frame."""
        return any(w.name.endswith(_TITLE) and w.active for w in LiveContext().windows)

    def click_launcher(self, row: int, *, times: int) -> None:
        """Click the launcher list's ``row``, ``times`` times in quick succession."""
        child = next(
            w for w in LiveContext().windows if "##launcher" in w.name and w.was_active
        )
        step = imgui.get_text_line_height_with_spacing()
        io = imgui.get_io()
        io.add_mouse_pos_event(child.pos.x + 10, child.pos.y + step * row + 6)
        self._display.frames(2)
        for _ in range(times):
            io.add_mouse_button_event(0, True)
            self._display.frames(1)
            io.add_mouse_button_event(0, False)
            self._display.frames(1)
        self._display.frames(3)

    @property
    def active_item(self) -> int:
        """Return the id of the widget being edited, or zero."""
        return int(LiveContext()._context.active_id)

    @property
    def strong_lists(self) -> set[str]:
        """Return the lists whose picked row is drawn strong: inverted ink."""
        ink = imgui.get_color_u32(imgui.get_style().color_(imgui.Col_.window_bg))
        strong: set[str] = set()
        for column in ("host", "launcher"):
            for window in LiveContext().windows:
                if f"##{column}" in window.name and window.was_active:
                    data = window.draw_list.vtx_buffer
                    if any(data[n].col == ink for n in range(data.size())):
                        strong.add(column)
        return strong

    @property
    def started(self) -> list[str]:
        """Return the ids of the menu items fired toward the Hub, in order."""
        return [m.element_id for m in self._display.queued if m.action == "menu"]
