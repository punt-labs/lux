"""PopupArbiter — the one place that opens modal popups and notices dismissals.

ImGui keeps one open popup per stack level, and opening another at that level
closes the first. A popup that vanishes from the stack therefore means one of
two things the renderer cannot tell apart from inside its own ``begin``: the user
dismissed it, or the arbiter itself displaced it. The arbiter removes the
guess. Every ``open_popup`` goes through :meth:`admit`, which marks each popup
it displaces as waiting at that moment; :meth:`begin_frame` then treats a shown
popup that has left the stack, with no other popup in its place, as dismissed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.replica.popup_ledger import PopupLedger, PopupState
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.replica.popup_ledger import PopupSlot

__all__ = ["PopupArbiter"]


@final
class PopupArbiter:
    """Open popups, wait the displaced ones, and report each dismissal once."""

    _NO_SCENE: ClassVar[HubScopedKey] = HubScopedKey(HubId.stub(), "")

    _ledger: PopupLedger
    _scene: HubScopedKey
    _frame: int
    _escaped: int
    __slots__ = ("_escaped", "_frame", "_ledger", "_scene")

    def __new__(cls, ledger: PopupLedger) -> Self:
        self = super().__new__(cls)
        self._ledger = ledger
        self._scene = cls._NO_SCENE
        self._frame = 0
        self._escaped = 0
        return self

    @property
    def scene(self) -> HubScopedKey:
        """Return the scene being painted, the one popups and events are scoped to.

        Raises:
            ProgrammerError: No scene is being painted. An event fired outside one
                would be addressed to whichever scene was painted last.
        """
        if not self._scene.local:
            msg = "no scene is being painted"
            raise ProgrammerError(msg)
        return self._scene

    def enter_scene(self, scene: HubScopedKey) -> None:
        """Scope the popups admitted from now on to ``scene``."""
        self._scene = scene

    def leave_scene(self) -> None:
        """End the scene's paint: popups and events are scoped to no scene."""
        self._scene = self._NO_SCENE

    def begin_frame(self) -> None:
        """Report what the user dismissed since the last frame, before any element."""
        self._frame += 1
        self._sweep()

    def _sweep(self) -> None:
        """Report the popup the user dismissed and wait the ones that left with it.

        The lowest shown popup that left the stack with nothing at its level was
        dismissed. Anything above it left with it, and a popup replaced by
        another popup, or one nobody rendered lately, is only waiting.
        """
        stack = [p.popup_id for p in imgui.get_current_context().open_popup_stack]
        is_lowest_gone = True
        for slot in self._ledger.shown():
            if self._is_in_stack(slot, stack):
                continue
            is_dismissed = (
                is_lowest_gone
                and len(stack) <= slot.level
                and slot.seen >= self._frame - 1
            )
            if is_dismissed:
                slot.close()
            else:
                slot.wait()
            is_lowest_gone = False

    def admit(
        self,
        element_id: str,
        popup_name: str,
        *,
        is_shown: bool,
        generation: int,
        report: Callable[[HubScopedKey], None],
    ) -> bool:
        """Open ``element_id``'s popup if it may be open now; return whether it is.

        Args:
            element_id: The popup element's id within the current scene.
            popup_name: The ImGui popup name, pinned to the element id by ``###``.
            is_shown: Whether the element is open; a closed one has no slot.
            generation: The showing the Hub stamped on the element. A close in
                flight belongs to one showing; a different one starts fresh.
            report: Tells the Hub the user dismissed the element, given the
                slot's own scene and Hub.
        """
        slot = self._current_slot(element_id, generation)
        if slot.state is PopupState.CLOSING:
            return False
        if not is_shown:
            self._ledger.forget(self._scene, element_id)
            return False
        if slot.state is PopupState.SHOWN and self._is_placed(slot, popup_name):
            slot.refresh(self._frame, report, generation)
            return True
        # A dismissal earlier in this frame must be seen before it reads as a
        # displacement by the popup about to open.
        self._sweep()
        level = len(imgui.get_current_context().begin_popup_stack)
        if self._is_held_back(slot, level):
            return False
        imgui.open_popup(popup_name)
        self._ledger.displace(level, slot)
        slot.show(level, imgui.get_id(popup_name), self._frame, report, generation)
        return True

    def _current_slot(self, element_id: str, generation: int) -> PopupSlot:
        """Return the slot of the showing ``generation`` of ``element_id``.

        The Hub answers a close by removing the element, which retires the slot.
        It drops the close of a showing it has since replaced and answers
        nothing, so a new showing is the only other way out of closing.
        """
        slot = self._ledger.slot(self._scene, element_id)
        if slot.state is PopupState.CLOSING and slot.generation != generation:
            self._ledger.forget(self._scene, element_id)
            slot = self._ledger.slot(self._scene, element_id)
        return slot

    @staticmethod
    def _is_placed(slot: PopupSlot, popup_name: str) -> bool:
        """Return whether ``slot`` is open where this render would open it.

        A layout change, such as a second scene joining the frame, renders the
        same popup under another id scope: its native id changes, and the open
        popup must be opened again there.
        """
        level = len(imgui.get_current_context().begin_popup_stack)
        return slot.level == level and slot.popup_id == imgui.get_id(popup_name)

    def close_on_escape(self) -> None:
        """Close the focused popup when Escape is pressed, one popup per frame.

        Real ImGui does not close a modal on Escape. The close is seen as any
        other dismissal at the next frame start. Popups end innermost first, and
        focus returns to the parent once a child closes, so the first popup to
        act on a press is the topmost and the press is spent on it.
        """
        if self._escaped == self._frame:
            return
        if imgui.is_window_focused() and imgui.is_key_pressed(
            imgui.Key.escape, repeat=False
        ):
            self._escaped = self._frame
            imgui.close_current_popup()

    @staticmethod
    def _is_held_back(slot: PopupSlot, level: int) -> bool:
        """Return whether ``slot`` must not open at ``level`` now.

        A popup whose own close was just reported stays shut, and a waiting one
        yields to whatever is open at its level.
        """
        if slot.state is PopupState.CLOSING:
            return True
        return slot.state is PopupState.WAIT and PopupArbiter._level_is_held(level)

    @staticmethod
    def _level_is_held(level: int) -> bool:
        return len(imgui.get_current_context().open_popup_stack) > level

    @staticmethod
    def _is_in_stack(slot: PopupSlot, stack: list[int]) -> bool:
        return len(stack) > slot.level and stack[slot.level] == slot.popup_id
