"""ImGuiDialogRenderer — paint a DialogElement as an ImGui modal popup.

Refactored into the ``begin``/``paint``/``end`` Renderer Protocol so the
Element render skeleton drives it: ``begin`` asks the popup arbiter whether the
dialog may be open and begins it; the skeleton draws the dialog's child Buttons
through the default recursion; ``end`` closes the popup on Escape and applies
the hover tooltip.

Visibility is sourced from the dialog's own ``DialogModel`` so one state
machine — agent ``RemoveElement``, model dismiss, connection disconnect —
drives renderer behaviour. The arbiter, not the renderer, decides whether a
vanished popup was dismissed, and calls the report this renderer supplies.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.title_bar_width import TitleBarWidth
from punt_lux.wire.model.dialog_interaction import DialogClosed
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId

if TYPE_CHECKING:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
    from punt_lux.wire.model.elements.dialog import DialogElement
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["ImGuiDialogRenderer"]


@final
class ImGuiDialogRenderer:
    """Paint a ``DialogElement`` as an ImGui modal popup (begin/paint/end)."""

    _elem: DialogElement
    _factory: ImGuiRendererFactory

    def __new__(cls, elem: DialogElement, factory: ImGuiRendererFactory) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        self._factory = factory
        return self

    def begin(self) -> bool:
        """Open the popup if the arbiter admits it; return whether it is visible."""
        # The triple hash pins the popup identity to the element id alone, so a
        # title change never re-hashes the popup and spuriously dismisses it.
        popup_name = f"{self._elem.title or self._elem.id}###{self._elem.id}"
        if not self._factory.popups.admit(
            self._elem.id,
            popup_name,
            is_shown=self._elem.visible,
            generation=self._elem.generation,
            report=self._report_dismissed,
        ):
            return False
        # The title bar is not content, so floor the width at the title's width;
        # wider content still grows the popup (unbounded max).
        imgui.set_next_window_size_constraints(
            (TitleBarWidth.measure(self._elem.title or self._elem.id).minimum(), 0.0),
            (imgui.FLT_MAX, imgui.FLT_MAX),
        )
        visible, _p_open = imgui.begin_popup_modal(popup_name, True)  # noqa: FBT003
        return visible

    def paint(self) -> None:
        """Paint no body widget because the dialog body consists of children.

        The rect is recorded in ``end`` after the children have laid out — the
        skeleton runs ``paint`` before the children, so recording here would
        capture the pre-layout size of an auto-sizing popup.
        """

    def end(self, *, opened: bool) -> None:
        """Record the settled rect, close on Escape, end the popup, apply tooltip.

        The record runs while the popup is still current but after the children
        have laid out, so an auto-sized dialog reports its settled size.
        """
        if opened:
            self._factory.geometry.record_window(self._elem.id, self._elem.kind)
            self._factory.popups.close_on_escape()
            imgui.end_popup()
        self._factory.apply_tooltip(self._elem)

    def _report_dismissed(self, scene: HubScopedKey) -> None:
        """Route the user's dismissal to the Hub, where the dialog is removed.

        The ``visible`` guard skips a dialog already closed on the Hub whose
        replica has not yet been dropped.
        """
        if self._elem.visible:
            self._elem.fire(
                DialogClosed(
                    scene_id=SceneId(scene.local),
                    element_id=ElementId(self._elem.id),
                    owner_id=ClientId("__display__"),
                    generation=self._elem.generation,
                    hub_token=scene.hub.wire_token,
                )
            )
