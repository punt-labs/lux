"""ImGuiGroupRenderer — paint a GroupElement as a rows or columns layout.

The container counterpart to the leaf adapters. ``ImGuiGroupRenderer.for_element``
builds the renderer for the group's layout: a rows group opens
imgui-bundle's vertical stack (``begin_vertical``) and the render skeleton
paints the children through the default recursion; a columns group opens one
table row with one equal-width column per child
(``TableFlags_.sizing_stretch_same``) and ``GroupElement._render_children``
advances to the next cell before each child. A cell, unlike the window, is what
a child measures itself against, so a full-width child fills its own column
instead of pushing the next one off the right edge, and a child whose expansion
paints several items grows DOWN inside its column.

``paint`` is a no-op — a container's only body is its children, exactly as
``ImGuiDialogRenderer.paint`` is a no-op. The columns renderer satisfies
``ColumnsRenderer`` (the per-child block surface) so the domain ``GroupElement``
stays ImGui-free, mirroring the tab bar's ``TabContainerRenderer``. A
``GroupElement``'s ``layout`` is ``Literal["rows", "columns"]``, so those two
are the only cases it sees.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.column_plan import ColumnCursor, ColumnPlan
from punt_lux.display.renderers.imgui.column_sizing import ColumnSized, ColumnSizing
from punt_lux.wire.model.renderer import Renderer

if TYPE_CHECKING:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
    from punt_lux.wire.model.element_abc import Element
    from punt_lux.wire.model.elements.group import GroupElement

__all__ = ["ImGuiGroupRenderer"]


class ImGuiGroupRenderer(Renderer):
    """Paint a ``GroupElement``; ``for_element`` builds its layout's renderer."""

    _elem: GroupElement
    _factory: ImGuiRendererFactory

    def __new__(cls, elem: GroupElement, factory: ImGuiRendererFactory) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        self._factory = factory
        return self

    @classmethod
    def for_element(
        cls, elem: GroupElement, factory: ImGuiRendererFactory
    ) -> ImGuiGroupRenderer:
        """Return the renderer for ``elem``'s layout: the one place it is chosen."""
        layout_cls = (
            ImGuiColumnsGroupRenderer
            if elem.layout == "columns"
            else ImGuiRowsGroupRenderer
        )
        return layout_cls(elem, factory)


class _ChildrenOnlyBody:
    """A container whose only body is its children."""

    __slots__ = ()

    def paint(self) -> None:
        """No-op — the group's only body is its children (default recursion)."""


@final
class ImGuiRowsGroupRenderer(ColumnSized, _ChildrenOnlyBody, ImGuiGroupRenderer):
    """A vertical stack; the default recursion paints each child below the last."""

    def min_width_ems(self) -> float:
        """Return the width, in text lines, its widest child needs in a column."""
        return ColumnSizing.content_ems(self._widest_child_ems)

    def column_widths(self) -> tuple[float, float]:
        """Return the need, and the readable column a stack can be cut to."""
        return self.min_width_ems(), ColumnSizing.STRETCH.min_ems

    def _widest_child_ems(self) -> float:
        needs = (
            ColumnSizing.min_ems_of(self._factory(child))
            for child in self._elem.children
        )
        return max(needs, default=0.0)

    def begin(self) -> bool:
        """Open the vertical stack; always visible."""
        imgui.begin_vertical(self._elem.id)
        return True

    def end(self, *, opened: bool) -> None:
        """Close the stack, then apply the hover tooltip."""
        if opened:
            imgui.end_vertical()
        self._factory.apply_tooltip(self._elem)


@final
class ImGuiColumnsGroupRenderer(ColumnSized, _ChildrenOnlyBody, ImGuiGroupRenderer):
    """One table row per ``GroupElement.COLUMN_LIMIT`` children, one column each."""

    _cursor: ColumnCursor

    def __new__(cls, elem: GroupElement, factory: ImGuiRendererFactory) -> Self:
        self = super().__new__(cls, elem, factory)
        renderers = [factory(child) for child in elem.children]
        plan = ColumnPlan.for_renderers(renderers, elem.COLUMN_LIMIT)
        self._cursor = ColumnCursor(plan, f"##columns_{elem.id}")
        return self

    def min_width_ems(self) -> float:
        """Return the width, in text lines, a content-fit window gives this group."""
        return self._cursor.min_width_ems()

    def column_widths(self) -> tuple[float, float]:
        """Return the group's need and the width, in text lines, it can be cut to."""
        return self.min_width_ems(), self._cursor.floor_width_ems()

    def begin(self) -> bool:
        """Open a bounding group and, inside it, the first row's table.

        The group makes the hover tooltip cover every column. The children paint
        only while the table is open; an empty group opens no table.
        """
        imgui.begin_group()
        try:
            return self._cursor.open()
        except BaseException:
            # The render skeleton calls ``end`` only for a ``begin`` that returned.
            self._close()
            raise

    def paint_child(self, child: Element) -> None:
        """Paint ``child`` in the next cell, if that cell's row opened."""
        if self._cursor.next_cell():
            child.render()

    def end(self, *, opened: bool) -> None:
        """Close the open table (if any) and the group, then apply the tooltip."""
        _ = opened
        self._close()
        self._factory.apply_tooltip(self._elem)

    def _close(self) -> None:
        """End the open table, if any, and always the group.

        The cursor marks its table closed before ending it, so an ``end_table``
        that raises cannot make a later close end it twice.
        """
        try:
            self._cursor.close()
        finally:
            imgui.end_group()
