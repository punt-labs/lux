"""PanelWindow -- the life of a floating window the Display draws itself."""

from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["PanelWindow"]


@final
class PanelWindow:
    """Own one panel's opening, centring, focus and the keys that shut it.

    The panel floats above the tiles, is as large as its content, takes no tile,
    and never touches which tile is selected. Its owner paints what goes inside.

    Three keys shut it: its chord again, Escape while it has focus, and Close
    while it has focus. A panel without focus leaves both Escape and Close to the
    tile that has it, so a terminal running vim keeps its Escape.

    ``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
    """

    _CENTRING_FRAMES: ClassVar[int] = 3
    _RAISES: ClassVar[count[int]] = count(1)
    _raised_at: int
    _name: str
    _has_lists: bool
    _open: bool
    _focused: bool
    _centring: int
    __slots__ = (
        "_centring",
        "_focused",
        "_has_lists",
        "_name",
        "_open",
        "_raised_at",
    )

    def __new__(cls, name: str, *, has_lists: bool = False) -> Self:
        """Build a shut panel; ``name`` is the title and id ImGui keys it on.

        ``has_lists`` says the panel draws child windows, which a click
        focuses without the panel losing the keyboard.
        """
        self = super().__new__(cls)
        self._name = name
        self._has_lists = has_lists
        self._open = False
        self._focused = False
        self._centring = 0
        self._raised_at = 0
        return self

    @property
    def is_open(self) -> bool:
        """Return whether the panel is showing."""
        return self._open

    @property
    def has_focus(self) -> bool:
        """Return whether the panel reads the keyboard."""
        return self._focused

    @property
    def raised_at(self) -> int:
        """Return when the panel was last opened or clicked; higher is later.

        Each panel raises itself as it is drawn, so drawing them in this order
        leaves the latest one in front.
        """
        return self._raised_at

    def open(self) -> None:
        """Show the panel, in front of everything else."""
        self._raised_at = next(self._RAISES)
        self._open = True
        self._centring = self._CENTRING_FRAMES

    def close(self) -> None:
        """Shut the panel."""
        self._open = False
        self._focused = False

    def take_close(self) -> bool:
        """Shut the panel and return True if it has focus; else leave it and say no."""
        if self._open and self._focused:
            self.close()
            return True
        return False

    def render(self, imgui: Any, flags: int, paint: Callable[[Any], None]) -> None:
        """Draw the panel while it is open; Escape or its close button shuts it."""
        if not self._open:
            return
        self._centre(imgui)
        wants_open = True  # ImGui writes the close button's answer back
        window = imgui.WindowFlags_
        every = window.no_collapse.value | window.always_auto_resize.value
        _, still_open = imgui.begin(self._name, wants_open, int(every) | flags)
        try:
            # A click on a tile raises the tile over the panel; the panel takes
            # its place back, as the frame chip does, without taking focus.
            # An open menu or popup stays above the panel.
            if not imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id.value):
                imgui.internal.bring_window_to_display_front(
                    imgui.internal.get_current_window()
                )
            if self._clicked(imgui):
                self._raised_at = next(self._RAISES)
            self._focused = self._reads_keys(imgui)
            if not still_open or self._escaped(imgui):
                self.close()
                return
            paint(imgui)
        finally:
            imgui.end()  # a raising draw must not leave the window stack unbalanced

    @staticmethod
    def _clicked(imgui: Any) -> bool:
        """Report a left click on this window or a child of it."""
        inside = imgui.HoveredFlags_.child_windows.value
        return bool(imgui.is_window_hovered(inside)) and bool(
            imgui.is_mouse_clicked(imgui.MouseButton_.left)
        )

    def _reads_keys(self, imgui: Any) -> bool:
        if self._has_lists:
            inside = imgui.FocusedFlags_.child_windows.value
            return bool(imgui.is_window_focused(inside))
        return bool(imgui.is_window_focused())

    def _escaped(self, imgui: Any) -> bool:
        """Report Escape pressed while this window has focus."""
        return self._focused and bool(imgui.is_key_pressed(imgui.Key.escape))

    def _centre(self, imgui: Any) -> None:
        """Bring the window to the front and keep it centred while it settles.

        ImGui hangs a window from its pivot by the size it had last frame, which
        is none at all on the frame the window appears, so the request is repeated
        for a few frames. After that the window is the user's to move.
        """
        if not self._centring:
            return
        self._centring -= 1
        imgui.set_next_window_focus()
        view = imgui.get_main_viewport()
        centre = (view.pos.x + view.size.x / 2, view.pos.y + view.size.y / 2)
        imgui.set_next_window_pos(centre, imgui.Cond_.always.value, (0.5, 0.5))
