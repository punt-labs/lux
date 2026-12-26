"""NameField -- one inline edit field: type, Return keeps, Escape cancels.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import Any, Literal, Self, final

__all__ = ["FieldOutcome", "NameField"]

type FieldOutcome = Literal["editing", "kept", "cancelled"]


@final
class NameField:
    """Edit one line of text in place, at most ``limit`` characters long.

    The field takes the keyboard when first drawn, its text selected. An edit
    ends once: Return keeps; Escape, a mouse button pressed outside it, or the
    keyboard going elsewhere, cancels. A kept field can be reopened, locked
    while its text is awaiting an answer.
    """

    _text: str
    _limit: int
    _outcome: FieldOutcome
    _is_active: bool  # has the keyboard reached it yet?
    _is_locked: bool
    __slots__ = ("_is_active", "_is_locked", "_limit", "_outcome", "_text")

    def __new__(cls, text: str, limit: int) -> Self:
        self = super().__new__(cls)
        self._text = text
        self._limit = limit
        self._outcome = "editing"
        self._is_active = self._is_locked = False
        return self

    @property
    def text(self) -> str:
        """Return the text as typed."""
        return self._text

    @property
    def outcome(self) -> FieldOutcome:
        """Return whether it is still being edited, was kept or was cancelled."""
        return self._outcome

    @staticmethod
    def lead(imgui: Any) -> float:
        """Return how far before its first letter the box starts."""
        return float(int(imgui.get_style().frame_padding.x * 0.5))

    def reopen(self, *, is_locked: bool) -> None:
        """Edit the same text again; a locked field shows it and takes no change."""
        self._outcome = "editing"
        self._is_active = False
        self._is_locked = is_locked

    def unlock(self) -> None:
        """Take changes again."""
        self._is_locked = False

    def render(self, imgui: Any, at: Any, right: float, height: float) -> None:
        """Draw the field so its first letter is at ``at.x``.

        The box starts a little before it, at ``at.y``, and ends at ``right``.
        """
        if not self._is_active:
            imgui.set_window_focus()
            imgui.set_keyboard_focus_here()
        lead = self.lead(imgui)
        imgui.set_cursor_screen_pos((at.x - lead, at.y))
        inset = max((height - imgui.get_font_size()) * 0.5, 0.0)
        imgui.push_style_var(imgui.StyleVar_.frame_padding.value, (lead, inset))
        imgui.set_next_item_width(right - at.x + lead)
        flags = imgui.InputTextFlags_
        _, self._text = imgui.input_text(
            "##name_field",
            self._text,
            flags.auto_select_all.value
            | flags.callback_edit.value
            | (flags.read_only.value if self._is_locked else 0),
            self._hold_to_limit,
        )
        imgui.pop_style_var()
        self._note_end(imgui)

    def _note_end(self, imgui: Any) -> None:
        """Note how the edit ended, if the field has just let the keyboard go."""
        if imgui.is_item_deactivated():
            keys = (imgui.Key.enter, imgui.Key.keypad_enter)
            is_kept = any(imgui.is_key_pressed(key) for key in keys)
            self._outcome = "kept" if is_kept else "cancelled"
        elif self._is_active and self._is_pressed_outside(imgui):
            self._outcome = "cancelled"  # only a left press deactivates the item
        self._is_active = self._is_active or imgui.is_item_active()

    def _is_pressed_outside(self, imgui: Any) -> bool:
        """Return whether a mouse button went down off the field this frame."""
        buttons = range(imgui.MouseButton_.count.value)
        pressed = any(imgui.is_mouse_clicked(button) for button in buttons)
        return pressed and not imgui.is_item_hovered()

    def _hold_to_limit(self, data: Any) -> int:
        """Take back what was just typed or pasted past the limit."""
        if (excess := len(data.buf) - self._limit) > 0:
            before = data.buf.encode()[: data.cursor_pos].decode()
            kept = len(before[:-excess].encode())
            data.delete_chars(kept, len(before.encode()) - kept)
        return 0
