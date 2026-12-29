"""A real-ImGui display driven by key presses, for docking and window order."""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from tests.display.real_imgui_popups import RealImguiPopups

__all__ = ["DockDisplay"]


@final
class DockDisplay:
    """One headless display holding frames, pressed and clicked as a user would."""

    _display: RealImguiPopups
    __slots__ = ("_display",)

    def __new__(cls, display: RealImguiPopups) -> Self:
        self = super().__new__(cls)
        self._display = display
        return self

    @property
    def base(self) -> RealImguiPopups:
        """The underlying popup display."""
        return self._display

    def show(self, frame: str, *, floating: bool = False) -> None:
        """Open ``frame`` on a one-line text scene and select it, as a person does.

        A window that arrives by itself does not take the selection.
        """
        self._display.show_wire(
            frame,
            {"kind": "text", "id": f"{frame}-t", "content": frame},
            flags={"floating": True} if floating else None,
        )
        self._display.frames(4)
        self.select(frame)

    def select(self, frame: str) -> None:
        """Select ``frame`` as a menu does."""
        self._display.layout.raised(self._display.key(frame))
        self._display.frames(3)

    def selected(self) -> str:
        """Return the selected frame's id, empty when none is."""
        key = self._display.layout.selected
        return "" if key is None else key.local

    def docked(self) -> set[str]:
        """Return the ids of the docked frames."""
        scenes = self._display._server._scenes
        return {f.frame_id for f in scenes.docked_frames()}

    def is_floating(self, frame: str) -> bool:
        """Return whether ``frame`` floats above the tiles."""
        layout = self._display.layout._layout
        return self._display.key(frame) in layout._floats

    def dock(self) -> None:
        """Press the Dock Frame chord."""
        self._press(imgui.Key.s, alt=True)

    def undock(self) -> None:
        """Press the Undock Frame chord."""
        self._press(imgui.Key.s, alt=False)

    def close(self) -> None:
        """Press the Close Frame chord."""
        self._press(imgui.Key.w, alt=False)

    def click_title(self, window: str) -> None:
        """Click near the top left of ``window``, on its title bar."""
        found = next(w for w in LiveContext().windows if w.name == window)
        io = imgui.get_io()
        io.add_mouse_pos_event(found.pos.x + 20, found.pos.y + 8)
        self._display.frames(2)
        io.add_mouse_button_event(0, True)
        self._display.frames(2)
        io.add_mouse_button_event(0, False)
        self._display.frames(4)

    def order(self) -> list[str]:
        """Return the window names from back to front."""
        return [w.name for w in LiveContext().windows if w.was_active]

    def _press(self, letter: imgui.Key, *, alt: bool) -> None:
        io = imgui.get_io()
        mac = io.config_mac_osx_behaviors
        keys = (
            [imgui.Key.mod_ctrl] if mac else [imgui.Key.mod_ctrl, imgui.Key.mod_shift]
        )
        if alt:
            keys.append(imgui.Key.mod_alt)
        keys.append(letter)
        for key in keys:
            io.add_key_event(key, True)
        self._display.frames(2)
        for key in reversed(keys):
            io.add_key_event(key, False)
        self._display.frames(4)
