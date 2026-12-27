"""TypingRoute -- which pressed keys are typing, and which stay with the clicked frame.

A click gives ImGui's window focus to the frame clicked, even one that reads no
keys. Focus is left there, so that frame can scroll and copy, until a key that
types arrives; that key and those after it go to the input owner.

=============================================  ==============================
Keys                                           Where they go
=============================================  ==============================
Characters, letters, digits, punctuation,      The input owner
Space, Enter, Tab, Backspace, Delete, Escape,
alone or with Alt or Ctrl (paste included)
Ctrl+C, Shift or not (Cmd on macOS; the        The focused frame if it would
physical Ctrl there types)                     copy something, else the input
                                               owner
Ctrl+A, the same way                           The focused frame if it is a
                                               code block or would copy, else
                                               the input owner
Arrows, Home, End, Page Up and Down, Insert,   The focused frame
F1 to F12, the wheel
Chords the Display claimed                     The Display
=============================================  ==============================
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from imgui_bundle import imgui as _imgui

from punt_lux.display.keys.app_focus import AppFocus
from punt_lux.display.keys.held_selection import HeldSelection
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.typing_target import TypingReach
from punt_lux.display.terminal.keymap import KEYMAP

if TYPE_CHECKING:
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["TypingRoute"]


@final
class TypingRoute:
    """Read this frame's keys and say whether the input owner must have them."""

    _MOVING: ClassVar[frozenset[_imgui.Key]] = frozenset(
        (
            _imgui.Key.left_arrow,
            _imgui.Key.right_arrow,
            _imgui.Key.up_arrow,
            _imgui.Key.down_arrow,
            _imgui.Key.home,
            _imgui.Key.end,
            _imgui.Key.page_up,
            _imgui.Key.page_down,
            _imgui.Key.insert,
            *(getattr(_imgui.Key, f"f{number}") for number in range(1, 13)),
        )
    )
    # ImGui's Ctrl is Cmd on macOS, so these are the platform's own two chords.
    _COPYING: ClassVar[frozenset[_imgui.Key]] = frozenset((_imgui.Key.c, _imgui.Key.a))
    _TERMINAL: ClassVar[frozenset[_imgui.Key]] = frozenset(map(_imgui.Key, KEYMAP))

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def taker(
        self,
        imgui: Any,
        owner: HubScopedKey | None,  # PY-TS-14 OK: no frame may read keys
        *,
        panel_held: bool,
    ) -> HubScopedKey | None:  # PY-TS-14 OK: absence is no focus to move
        """Return ``owner`` if focus must move to it for this frame's keys.

        Not while a panel of the Display's own has the focus.
        """
        if owner is None or panel_held or not self.hands_over(imgui):
            return None
        return owner

    def reach(
        self,
        imgui: Any,
        owner: HubScopedKey | None,  # PY-TS-14 OK: no frame may read keys
        *,
        panel_held: bool,
    ) -> TypingReach:
        """Return where a key typed now would go, for what a frame paints of it.

        No frame while Lux is not the active window, a panel of the Display's
        own or a text field has the keys, or a popup is open.
        """
        is_app_active = AppFocus.shared().is_active()
        is_elsewhere = (
            panel_held
            or not is_app_active
            or self.is_popup_open(imgui)
            or self._is_editing_text()
        )
        return TypingReach(None if is_elsewhere else owner, is_app_active)

    @staticmethod
    def _is_editing_text() -> bool:
        context = _imgui.get_current_context()
        return context is not None and context.io.want_text_input

    @staticmethod
    def is_popup_open(imgui: Any) -> bool:
        """Return whether any popup is open."""
        return bool(imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id.value))

    def is_left_busy(self, imgui: Any) -> bool:
        """Return whether the left button is held or was just released."""
        return bool(imgui.is_mouse_down(0) or imgui.is_mouse_released(0))

    def hands_over(self, imgui: Any) -> bool:
        """Return whether focus must move to the input owner for this frame's keys.

        Not while a button is held or just released (moving focus would end the
        drag or lose the click), a text field is being edited, or the Display has
        claimed a chord.
        """
        if imgui.is_any_mouse_down() or imgui.is_mouse_released(0):
            return False
        if not self._types(imgui):
            return False
        return not (imgui.get_io().want_text_input or KeyClaims.shared().any_claimed)

    def is_key_used(self, imgui: Any) -> bool:
        """Return whether any key arrived that types, copies or moves."""
        if self._types(imgui):
            return True
        chords = self._COPYING if imgui.get_io().key_ctrl else frozenset[_imgui.Key]()
        return self._pressed(imgui, self._MOVING | chords)

    def _types(self, imgui: Any) -> bool:
        """Return whether a key that types arrived."""
        io = imgui.get_io()
        if len(io.input_queue_characters):
            return True
        kept = self._kept(imgui)
        if not self._pressed(imgui, self._TERMINAL - self._MOVING - kept):
            return False
        # Off macOS the Super key's chords belong to the desktop.
        return io.config_mac_osx_behaviors or not io.key_super

    def _kept(self, imgui: Any) -> frozenset[_imgui.Key]:
        """Return the copy and select-all keys the focused frame has a use for."""
        if not (imgui.get_io().key_ctrl and self._pressed(imgui, self._COPYING)):
            return frozenset()
        selection = HeldSelection(imgui)
        if selection.exists():
            return self._COPYING
        if selection.is_in_code_block():
            return frozenset((_imgui.Key.a,))
        return frozenset()

    @staticmethod
    def _pressed(imgui: Any, keys: frozenset[_imgui.Key]) -> bool:
        return any(imgui.is_key_pressed(key) for key in keys)
