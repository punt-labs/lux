# pyright: reportUnknownMemberType=false, reportMissingModuleSource=false
"""Renderer for InputTextElement — a commit-on-idle single-line text input.

Idle, the buffer tracks ``elem.value``; while edited the local buffer wins and a
Hub value is deferred, so pipelined edits cannot clobber live typing. An
``on_commit`` input fires one ``ValueChanged`` on blur or Enter; a ``live`` input
(a search box) fires one after each pause in typing and flushes any unsent edit
on blur, staying in edit mode across its own commits. Events are wrapped for
remote dispatch.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.commit_gate import CommitGate, gate_for
from punt_lux.display.renderers.imgui.continuous_edit_accessors import StrValueAccessor
from punt_lux.display.renderers.imgui.continuous_edit_selection import (
    ContinuousEditArbiter,
)
from punt_lux.display.renderers.imgui.search_focus_arbiter import SearchFocusArbiter
from punt_lux.display.replica import WidgetState
from punt_lux.wire.model.elements.input_text import InputTextElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction import ValueChanged

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["InputTextRenderer"]

# The str accessor is stateless, so one shared instance serves every frame.
_ACCESSOR = StrValueAccessor()


class InputTextRenderer:
    """Render an InputTextElement under the commit-on-idle rule.

    Holds the per-scene ``WidgetState`` and builds a fresh
    ``ContinuousEditArbiter`` (with a ``StrValueAccessor``) per frame; the
    arbiter owns the buffer/editing slots, so this stays a thin ImGui seam.
    """

    _widget_state: WidgetState
    _clock: Callable[[], float]

    def __new__(
        cls,
        widget_state: WidgetState,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        self._widget_state = widget_state
        self._clock = clock
        return self

    @property
    def widget_state(self) -> WidgetState:
        """Return the per-scene widget state the buffer/honour slots live in."""
        return self._widget_state

    @widget_state.setter
    def widget_state(self, value: WidgetState) -> None:
        """Re-thread the renderer to the scene being rendered."""
        self._widget_state = value

    def render(self, elem: InputTextElement) -> None:
        arbiter = ContinuousEditArbiter(self._widget_state, elem.id, _ACCESSOR)
        gate = gate_for(elem.behavior.commit, self._widget_state, elem.id, self._clock)
        focus = self._arm_focus(elem)
        label = f"{elem.label}##{elem.id}"
        changed, text = imgui.input_text_with_hint(
            label, elem.hint, arbiter.resolve(elem.value)
        )
        if imgui.is_item_active():
            self._on_active(elem, arbiter, gate, changed=changed, text=text)
        else:
            arbiter.release()
        if imgui.is_item_deactivated_after_edit():
            self._on_deactivated(elem, arbiter, gate, focus, edited=changed, text=text)

    @classmethod
    def _on_active(
        cls,
        elem: InputTextElement,
        arbiter: ContinuousEditArbiter[str],
        gate: CommitGate,
        *,
        changed: bool,
        text: str,
    ) -> None:
        """Track the live buffer and fire when the commit mode's gate says so."""
        arbiter.observe(edited=changed, value=text)
        if gate.fires_while_active(edited=changed):
            cls._commit(elem, arbiter, gate, text)

    @classmethod
    def _on_deactivated(
        cls,
        elem: InputTextElement,
        arbiter: ContinuousEditArbiter[str],
        gate: CommitGate,
        focus: SearchFocusArbiter | None,
        *,
        edited: bool,
        text: str,
    ) -> None:
        """Flush an unsent edit on blur, then re-arm focus after an Enter."""
        if gate.flushes_on_blur(edited=edited, cancelled=cls._escape_pressed()):
            cls._commit(elem, arbiter, gate, text)
        if focus is not None and cls._enter_committed():
            focus.arm_refocus()  # return focus here after the user's Enter

    @staticmethod
    def _commit(
        elem: InputTextElement,
        arbiter: ContinuousEditArbiter[str],
        gate: CommitGate,
        text: str,
    ) -> None:
        """Fire one ``ValueChanged`` for ``text`` and open its echo window."""
        elem.fire(
            ValueChanged(
                scene_id=SceneId("__display__"),
                element_id=ElementId(elem.id),
                owner_id=ClientId("__display__"),
                value=text,
            )
        )
        arbiter.commit(text, elem.value)
        gate.sent()

    def _arm_focus(self, elem: InputTextElement) -> SearchFocusArbiter | None:
        """Steal keyboard focus for an autofocus input when armed; else no-op.

        Returns the arbiter (so ``render`` can re-arm after an enter-commit) for an
        autofocus input, or ``None`` for an ordinary input that never grabs focus.
        ``set_keyboard_focus_here`` targets the *next* widget, so it must run before
        the ``input_text`` call.
        """
        if not elem.behavior.autofocus:
            return None
        focus = SearchFocusArbiter(self._widget_state, elem.id)
        if focus.should_focus():
            imgui.set_keyboard_focus_here()
            focus.record_focused()
        return focus

    @staticmethod
    def _escape_pressed() -> bool:
        """Return whether Escape ended this edit (the widget reverts its text)."""
        return imgui.is_key_pressed(imgui.Key.escape)

    @staticmethod
    def _enter_committed() -> bool:
        """Return whether the just-ended edit was committed by an Enter key.

        Distinguishes an Enter-commit (refocus the search) from a blur-commit
        (the user clicked away — do not yank focus back).
        """
        return imgui.is_key_pressed(imgui.Key.enter) or imgui.is_key_pressed(
            imgui.Key.keypad_enter
        )
