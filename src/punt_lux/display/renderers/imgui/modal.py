# pyright: reportUnknownMemberType=false, reportMissingModuleSource=false
"""ImGuiModalRenderer — paint an ABC ``ModalElement`` as an ImGui modal popup.

The interactive-composite adapter: ``begin`` asks the popup arbiter whether the
popup may be open and begins it; the Element render skeleton draws the body
through the default child recursion; ``end`` closes the popup on Escape and
applies the tooltip. Visibility is sourced from the modal's own ``ModalModel``.

A plain modal has no child controllers, so the adapter supplies the report the
arbiter fires when the user dismisses it — the ✕ or Escape (an outside click is
blocked, not a dismiss). The report fires ``ModalClosed`` through the element's
handler registry (which the Display wrapped for remote dispatch); the Hub runs
the dismiss and re-pushes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.title_bar_width import TitleBarWidth
from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId

if TYPE_CHECKING:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
    from punt_lux.wire.model.elements.modal import ModalElement
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["ImGuiModalRenderer"]


@final
class ImGuiModalRenderer:
    """Paint an ABC ``ModalElement`` as an ImGui modal popup (begin/paint/end)."""

    _elem: ModalElement
    _factory: ImGuiRendererFactory

    # Minimum popup width. Without a size seed ImGui auto-sizes the modal to its
    # minimal content width and the ABC text renderer's work-rect wrapping
    # (DES-026) collapses every child to a one-character needle. The floor is
    # expandable (unbounded max) so wider content still grows; no wire size field.
    _MIN_WIDTH: ClassVar[float] = 320.0

    def __new__(cls, elem: ModalElement, factory: ImGuiRendererFactory) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        self._factory = factory
        return self

    def begin(self) -> bool:
        """Open the popup if the arbiter admits it; return whether it is visible."""
        # The triple hash pins the popup identity to the element id alone, so a
        # title change never re-hashes the popup.
        popup_name = f"{self._elem.title or self._elem.id}###{self._elem.id}"
        if not self._factory.popups.admit(
            self._elem.id,
            popup_name,
            is_shown=self._elem.open,
            generation=self._elem.generation,
            report=self._report_dismissed,
        ):
            return False

        # Floor the width before the popup is created: the fixed floor, or the
        # title bar's width when the title is longer (see ``_MIN_WIDTH``).
        title_width = TitleBarWidth.measure(self._elem.title or self._elem.id)
        imgui.set_next_window_size_constraints(
            (max(self._MIN_WIDTH, title_width.minimum()), 0.0),
            (imgui.FLT_MAX, imgui.FLT_MAX),
        )
        visible, _p_open = imgui.begin_popup_modal(popup_name, True)  # noqa: FBT003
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
        caught the needle defect — an auto-sized ~20px column. An outside click
        deliberately does NOT dismiss: a modal blocks its background.
        """
        if opened:
            self._factory.geometry.record_window(self._elem.id, self._elem.kind)
            self._factory.popups.close_on_escape()
            imgui.end_popup()
        self._factory.apply_tooltip(self._elem)

    def _report_dismissed(self, scene: HubScopedKey) -> None:
        """Route the user's dismissal to the Hub, where the modal is removed.

        The ``open`` guard skips a modal already closed on the Hub whose replica
        has not yet been dropped.
        """
        if self._elem.open:
            self._elem.fire(
                ModalClosed(
                    scene_id=SceneId(scene.local),
                    element_id=ElementId(self._elem.id),
                    owner_id=ClientId("__display__"),
                    generation=self._elem.generation,
                    hub_token=scene.hub.wire_token,
                )
            )
