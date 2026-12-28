"""ImGuiSplitPaneRenderer — the ImGui adapter for a draggable two-pane split.

Renders a ``SplitPaneElement``'s two children in ``begin_child`` regions with a
divider between them. The ``SplitAxis`` for the element's layout owns the
geometry; this owns the pane brackets and where the divider was left, which is
Display-local view state and never crosses to the Hub.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.side_split import SideSplit
from punt_lux.display.renderers.imgui.split_axis import SplitAxis, StackedSplit
from punt_lux.display.renderers.imgui.split_ratio_store import SplitRatioStore

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
    from punt_lux.display.settings.split_positions import SplitPositions
    from punt_lux.wire.model.elements.split_pane import SplitPaneElement

__all__ = ["ImGuiSplitPaneRenderer"]


@final
class ImGuiSplitPaneRenderer:
    """Paint a SplitPaneElement: two child regions and a draggable divider."""

    _axis: SplitAxis
    _elem: SplitPaneElement
    _factory: ImGuiRendererFactory
    _positions: SplitPositions | None  # PY-TS-14: None keeps no divider
    __slots__ = ("_axis", "_elem", "_factory", "_positions")

    def __new__(
        cls,
        elem: SplitPaneElement,
        factory: ImGuiRendererFactory,
        positions: SplitPositions | None = None,  # PY-TS-14: None keeps none
    ) -> Self:
        self = super().__new__(cls)
        self._positions = positions
        self._elem = elem
        self._factory = factory
        self._axis = SideSplit() if elem.layout == "columns" else StackedSplit()
        return self

    @classmethod
    def bound_to(
        cls,
        positions: SplitPositions | None,  # PY-TS-14: None keeps no divider
    ) -> Callable[[SplitPaneElement, ImGuiRendererFactory], Self]:
        """Return the adapter that keeps dividers in ``positions``."""

        def build(elem: SplitPaneElement, factory: ImGuiRendererFactory) -> Self:
            return cls(elem, factory, positions)

        return build

    def begin(self) -> bool:
        """Open nothing of its own — the panes open their own child regions."""
        return True

    def paint(self) -> None:
        """No-op — a split's only body is its two panes."""

    def end(self, *, opened: bool) -> None:
        """Apply the shared hover tooltip after the panes have painted."""
        _ = opened
        self._factory.apply_tooltip(self._elem)

    def open_first(self) -> None:
        """Open the first pane at the share in force."""
        ratio = self._store().ratio(self._elem.default_ratio)
        self._axis.open_first(self._elem.id, ratio)

    def close_first(self) -> None:
        """Close the first pane's child region."""
        imgui.end_child()

    def draw_divider(self) -> None:
        """Draw the divider; follow a drag, and keep it once let go."""
        store = self._store()
        before = store.ratio(self._elem.default_ratio)
        after = self._axis.divider(self._elem.id)
        if after != before:
            store.set_ratio(after)
        elif not imgui.is_mouse_down(0):
            store.keep()

    def open_second(self) -> None:
        """Open the second pane in the room left."""
        self._axis.open_second(self._elem.id)

    def close_second(self) -> None:
        """Close the second pane's child region."""
        imgui.end_child()

    def _store(self) -> SplitRatioStore:
        """Return this split's position, for the scene being painted.

        Asked for while painting: a renderer can be built when there is no scene.
        """
        return SplitRatioStore(
            self._factory.widget_state,
            self._elem.id,
            self._positions,
            self._factory.popups.scene.local,
        )
