# pyright: reportUnknownMemberType=false, reportMissingModuleSource=false
"""ImGuiModalRenderer — paint an ABC ``ModalElement`` as an ImGui modal popup.

The interactive-composite adapter: ``begin`` opens the popup (or reports it
hidden) and detects a ✕ dismiss; the Element render skeleton draws the body
through the default child recursion; ``end`` closes the popup, resolves Escape,
and applies the tooltip. Visibility is sourced from the modal's own
``ModalModel``.

A plain modal has no child controllers, so the adapter resolves its dismiss
gestures — the ✕ and Escape (an outside click is blocked, not a dismiss) — and
fires ``ModalClosed`` through the element's handler registry (which the Display
wrapped for remote dispatch); the Hub runs the dismiss and re-pushes, and the
widget-state dismiss latch keeps the popup shut until that re-push lands.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId

if TYPE_CHECKING:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
    from punt_lux.wire.model.elements.modal import ModalElement

__all__ = ["ImGuiModalRenderer"]


@final
class ImGuiModalRenderer:
    """Paint an ABC ``ModalElement`` as an ImGui modal popup (begin/paint/end)."""

    _elem: ModalElement
    _factory: ImGuiRendererFactory
    _open_key: str
    _dismiss_key: str

    # Open-latch values. ``_DISPLACED`` records that another popup took the
    # modal's ImGui stack level, so the modal waits instead of being dismissed.
    _OPEN: ClassVar[int] = 1
    _CLOSED: ClassVar[int] = 0
    _DISPLACED: ClassVar[int] = 2
    _ANY_POPUP: ClassVar[int] = (
        imgui.PopupFlags_.any_popup_id.value | imgui.PopupFlags_.any_popup_level.value
    )
    # Minimum popup width. Without a size seed ImGui auto-sizes the modal to its
    # minimal content width and the ABC text renderer's work-rect wrapping
    # (DES-026) collapses every child to a one-character needle. The floor is
    # expandable (unbounded max) so wider content still grows; no wire size field.
    _MIN_WIDTH: ClassVar[float] = 320.0

    def __new__(cls, elem: ModalElement, factory: ImGuiRendererFactory) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        self._factory = factory
        self._open_key = f"{elem.id}{WidgetState.OPEN_SUFFIX}"
        self._dismiss_key = f"{elem.id}{WidgetState.DISMISS_SUFFIX}"
        return self

    def begin(self) -> bool:
        """Open the modal popup; return whether it is visible this frame.

        ImGui keeps one open popup per stack level, so the popup can vanish for
        two reasons: the user closed it (nothing else is open), or another popup
        took its level (something else is open). Only the first is a dismiss; in
        the second the modal waits, latched ``_DISPLACED``, and reopens once the
        level is free.
        """
        ws = self._factory.widget_state
        if not self._elem.open:
            if (
                ws.get(self._open_key, self._CLOSED) != self._CLOSED
                or self._is_dismissed
            ):
                ws.set(self._open_key, self._CLOSED)
                ws.set(self._dismiss_key, self._CLOSED)
            return False

        popup_id = self._popup_id
        if not imgui.is_popup_open(popup_id) and not self._reopen(popup_id):
            return False

        # Floor the width before the popup is created (see ``_MIN_WIDTH``).
        imgui.set_next_window_size_constraints(
            (self._MIN_WIDTH, 0.0), (imgui.FLT_MAX, imgui.FLT_MAX)
        )
        visible, _p_open = imgui.begin_popup_modal(popup_id, True)  # noqa: FBT003
        if visible:
            ws.set(self._open_key, self._OPEN)
        return visible

    def paint(self) -> None:
        """Paint no body widget because the modal body consists of children.

        The rect is recorded in ``end`` after the children have laid out — the
        skeleton runs ``paint`` before the children, so recording here would
        capture the pre-layout width, the very needle-column signal this feature
        exists to catch.
        """

    def end(self, *, opened: bool) -> None:
        """Record the settled rect, close the popup on Escape, end the popup.

        The record runs while the popup is still current but after the children
        have laid out, so the recorded width is the settled size that would have
        caught the needle defect — an auto-sized ~20px column. Two gestures
        dismiss: the ✕ (begin_popup_modal reports not-visible) and Escape while
        focused (resolved here — real ImGui does not close a modal on Escape).
        An outside click deliberately does NOT dismiss: a modal blocks its
        background, chosen popover-vs-modal semantics.
        """
        if opened:
            self._factory.geometry.record_window(self._elem.id, self._elem.kind)
            if self._escape_dismissed():
                self._handle_external_close()
                imgui.close_current_popup()
            imgui.end_popup()
        self._factory.apply_tooltip(self._elem)

    @property
    def _popup_id(self) -> str:
        """Return the ImGui popup id, pinned to the element id by ``###``.

        The triple hash keeps a title change from re-hashing the popup, which
        would otherwise read as a dismiss.
        """
        return f"{self._elem.title or self._elem.id}###{self._elem.id}"

    @property
    def _is_dismissed(self) -> bool:
        """Return whether the user dismissed the modal and the Hub has not yet."""
        ws = self._factory.widget_state
        return bool(ws.get(self._dismiss_key, self._CLOSED) == self._OPEN)

    def _reopen(self, popup_id: str) -> bool:
        """Open the popup when it is not open; return whether to draw it now.

        Returns False for a dismissed modal, for one whose popup just vanished
        (a dismiss, or a displacement that waits), and for a displaced modal
        while another popup still holds the level.
        """
        ws = self._factory.widget_state
        if self._is_dismissed:
            return False
        latch = ws.get(self._open_key, self._CLOSED)
        other_is_open = imgui.is_popup_open("", self._ANY_POPUP)
        if latch == self._OPEN:
            if other_is_open:
                ws.set(self._open_key, self._DISPLACED)
            else:
                self._handle_external_close()
            return False
        if latch == self._DISPLACED and other_is_open:
            return False
        imgui.open_popup(popup_id)
        return True

    def _escape_dismissed(self) -> bool:
        """Return whether Escape dismissed the focused popup this frame.

        Focus-gated so only the topmost modal reacts to the key.
        """
        return bool(
            imgui.is_window_focused() and imgui.is_key_pressed(imgui.Key.escape)
        )

    def _handle_external_close(self) -> None:
        """Latch the dismiss and route the close to the Hub.

        The latch keeps the popup shut until the Hub's removal re-push lands, and
        firing ``ModalClosed`` through the element's wrapped registry sends the
        close to the Hub, where the built-in dismiss handler removes the modal.
        The event fires once — the ``open`` guard skips a modal already dismissed
        on the Hub whose replica has not yet been dropped.
        """
        ws = self._factory.widget_state
        ws.set(self._open_key, self._CLOSED)
        ws.set(self._dismiss_key, self._OPEN)
        if self._elem.open:
            self._elem.fire(
                ModalClosed(
                    scene_id=SceneId("__display__"),
                    element_id=ElementId(self._elem.id),
                    owner_id=ClientId("__display__"),
                )
            )
