# pyright: reportMissingModuleSource=false
"""ImGuiTreeRenderer — Renderer-Protocol adapter for ``TreeElement``.

The optional heading, then each top-level ``TreeNode`` and its subtree. A node
with children is a branch that opens on its arrow or a double click and draws
guide lines to its children. The Hub owns each branch's open state: the Display
writes it into ImGui every frame (``NodeOpenArbiter`` holds a user's toggle until
the Hub confirms it) and a toggle fires ``NodeToggled``. A node without an id
cannot be reported, so its ``open`` is applied once and the user keeps control.
A selected node is highlighted from the Hub's selection; a node with its own
``color`` paints its label in it. A click on a node's label (not its arrow) fires
``NodeSelected``. Each node is keyed under its own ImGui id scope, so an id with
``#`` in it cannot reach the label. ``flat`` toggles branches inline
(``NoTreePushOnOpen``) and renders leaves as selectable items.

Every tree scrolls once to a newly selected row that is out of view, unless the
person selected it by clicking it (``TreeFollow``). A tree with ``filter`` has
a box above rows that scroll on their own, and while it holds text a flat list
of matching leaves replaces the tree (``TreeFilter``).

A folder the agent has not listed yet (``children_state == "unloaded"``) draws as
a branch with no rows under it; opened, it shows a dim "loading" hint until the
agent's answer replaces it with a loaded folder. The Display never reads a file.

A long run of siblings is clipped: only the rows in view are submitted
(``ListClipper``, or ``CellRows`` inside a table cell such as a column), so a
5,000-entry folder costs the visible rows a frame. An
open folder is taller than its siblings, so it ends a run and is painted whole;
a closed or unloaded folder is one row and stays inside the run.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.cell_rows import CellRows
from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.renderers.imgui.node_open_arbiter import NodeOpenArbiter
from punt_lux.display.renderers.imgui.tree_filter import TreeFilter
from punt_lux.display.renderers.imgui.tree_follow import TreeFollow
from punt_lux.display.renderers.imgui.tree_rows import RowLook
from punt_lux.wire.model.elements.tree import TreeElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.wire.model.elements.tree_node import TreeNode

__all__ = ["ImGuiTreeRenderer"]


@final
class ImGuiTreeRenderer(LeafRenderer[TreeElement]):
    """Paint a TreeElement's heading and recursive nodes + the shared tooltip."""

    _LEAF: ClassVar[int] = imgui.TreeNodeFlags_.leaf.value
    _NO_PUSH: ClassVar[int] = imgui.TreeNodeFlags_.no_tree_push_on_open.value
    _ONCE: ClassVar[int] = imgui.Cond_.once.value
    _ALWAYS: ClassVar[int] = imgui.Cond_.always.value
    _SELECTED: ClassVar[int] = imgui.TreeNodeFlags_.selected.value
    # The highlight covers the whole row, so the click target has to as well.
    _ROW: ClassVar[int] = (
        imgui.TreeNodeFlags_.span_avail_width.value
        | imgui.TreeNodeFlags_.frame_padding.value
    )
    _BRANCH: ClassVar[int] = (
        imgui.TreeNodeFlags_.open_on_arrow.value
        | imgui.TreeNodeFlags_.open_on_double_click.value
        | imgui.TreeNodeFlags_.draw_lines_to_nodes.value
    )

    _CLIP_FROM: ClassVar[int] = 64

    __slots__ = ()

    def _paint_widget(self) -> None:
        """Draw the tree under a per-element id scope, then heading and nodes.

        An anonymous element (id == "") falls back to object identity so two
        same-labelled anonymous trees don't share ImGui expansion state.
        """
        elem = self._elem
        arbiter = NodeOpenArbiter(self._factory.widget_state, elem.id)
        imgui.push_id(elem.id or f"anon-{id(elem)}")
        try:
            if elem.label:
                imgui.text(elem.label)
            arbiter.drop_gone(elem.tree_nodes)
            follow = TreeFollow.of(self._factory.widget_state, elem.id)
            follow.observe(elem.selected_node_ids)
            if elem.filter:
                self._paint_filtered(arbiter, follow)
            else:
                self._paint_siblings(elem.nodes, "", arbiter)
        finally:
            imgui.pop_id()

    def _paint_filtered(self, arbiter: NodeOpenArbiter, follow: TreeFollow) -> None:
        """Paint the filter box, then the matches or the tree scrolling under it."""
        box = TreeFilter.of(self._factory.widget_state, self._elem.id)
        box.paint_box(self._elem, self._select)
        box.begin_rows(fills=self._factory.arrival.log_room.fills(self._elem))
        if box.filtering:
            # The tree comes back with the selection in view.
            follow.rearm()
            box.paint_matches(self._elem.selected_node_ids, self._select)
        else:
            self._paint_siblings(self._elem.nodes, "", arbiter)
        box.end_rows()

    def _follow(self) -> TreeFollow:
        return TreeFollow.of(self._factory.widget_state, self._elem.id)

    def _paint_siblings(
        self, nodes: Sequence[TreeNode], parent: str, arbiter: NodeOpenArbiter
    ) -> None:
        """Paint ``nodes`` in order, clipping every run of single-row siblings."""
        if len(nodes) < self._CLIP_FROM:
            self._paint_range(nodes, (0, len(nodes)), parent, arbiter)
            return
        start = 0
        tall = (i for i, n in enumerate(nodes) if self._is_tall(n, arbiter))
        for stop in (*tall, len(nodes)):
            self._paint_clipped(nodes, (start, stop), parent, arbiter)
            if stop < len(nodes):
                self._paint_range(nodes, (stop, stop + 1), parent, arbiter)
            start = stop + 1

    @staticmethod
    def _is_tall(node: TreeNode, arbiter: NodeOpenArbiter) -> bool:
        """Report whether ``node`` paints more than one row: it is open with children.

        A closed or unloaded folder is one row, like a file. A branch without an id
        is left to the user, so it may open at any moment and counts as tall.
        """
        if not node.children:
            return False
        if not node.id:
            return True
        return arbiter.effective_open(node.id, authoritative=node.open)

    def _paint_clipped(
        self,
        nodes: Sequence[TreeNode],
        span: tuple[int, int],
        parent: str,
        arbiter: NodeOpenArbiter,
    ) -> None:
        """Paint only the rows of ``nodes[start:stop]`` in view, each one row tall."""
        start, stop = span
        if start >= stop:
            return
        unseen = self._follow().unseen(nodes, span)
        # A columns group is a table, and the list clipper asserts inside a cell.
        if imgui.table_get_column_count() > 0:
            for first, last in CellRows.spans(stop - start, unseen):
                self._paint_range(nodes, (start + first, start + last), parent, arbiter)
            return
        clipper = imgui.ListClipper()
        clipper.begin(stop - start)
        for offset in unseen:
            clipper.include_item_by_index(offset)
        while clipper.step():
            span = (start + clipper.display_start, start + clipper.display_end)
            self._paint_range(nodes, span, parent, arbiter)

    def _paint_range(
        self,
        nodes: Sequence[TreeNode],
        span: tuple[int, int],
        parent: str,
        arbiter: NodeOpenArbiter,
    ) -> None:
        """Paint ``nodes[start:stop]``; a node's key is its index among ``nodes``."""
        for i in range(*span):
            key = self._node_key(nodes[i], i)
            self._paint_node(nodes[i], f"{parent}/{key}" if parent else key, arbiter)

    def _paint_node(self, node: TreeNode, path: str, arbiter: NodeOpenArbiter) -> None:
        """Paint one node under its own id scope, then recurse into its children."""
        imgui.push_id(path)
        try:
            self._paint_scoped(node, path, arbiter)
        finally:
            imgui.pop_id()

    def _paint_scoped(
        self, node: TreeNode, path: str, arbiter: NodeOpenArbiter
    ) -> None:
        """Paint ``node`` and its open children; the caller holds the id scope."""
        label = f"{node.label}##node"
        if self._elem.flat and not node.has_arrow():
            opened, clicked = False, self._flat_leaf(node, label)
        else:
            opened, clicked = self._tree_node(node, label, arbiter)
        if clicked:
            self._follow().clicked(node.id)
            self._select(node)
        if opened:
            self._paint_siblings(node.children, path, arbiter)
            if not self._elem.flat:
                imgui.tree_pop()

    def _tree_node(
        self, node: TreeNode, label: str, arbiter: NodeOpenArbiter
    ) -> tuple[bool, bool]:
        """Draw a branch or a leaf; return ``(is_open, was_clicked)``.

        A click on the arrow toggles the branch and is not a selection.
        """
        asked = self._ask_open(node, arbiter)
        lit = RowLook.lit(selected=self._is_selected(node))
        # The hint shares the row, so it is painted before the row is closed.
        with RowLook.touching():
            with RowLook.coloured(node), lit:
                opened = imgui.tree_node_ex(label, self._node_flags(node))
            self._follow().reveal(node)
            RowLook.tell_if_cut(node, imgui.get_tree_node_to_label_spacing())
            if asked is not None and opened != asked:
                arbiter.note_pending(node.id, is_open=opened)
                self._toggled(node, is_open=opened)
            # Asked of the row before the hint beside it becomes the last item.
            clicked = imgui.is_item_clicked() and not imgui.is_item_toggled_open()
            if opened and node.children_state == "unloaded":
                self._loading_hint()
        # A leaf or an unloaded folder pushes no ImGui tree scope, so there is
        # nothing to descend into or pop even though ImGui reports it "open".
        return opened and bool(node.children), clicked

    def _ask_open(self, node: TreeNode, arbiter: NodeOpenArbiter) -> bool | None:
        """Write the open state ImGui must show; return it, or ``None`` if unowned.

        An addressed branch is written every frame (the Hub owns it) and a user
        toggle is reported. An unaddressed one is written once and left to the
        user; ``None`` tells the caller there is nothing to report.
        """
        if not node.has_arrow():
            return None
        if not node.id:
            if node.open:
                imgui.set_next_item_open(is_open=True, cond=self._ONCE)
            return None
        asked = arbiter.effective_open(node.id, authoritative=node.open)
        imgui.set_next_item_open(is_open=asked, cond=self._ALWAYS)
        return asked

    @staticmethod
    def _loading_hint() -> None:
        """Mark an open folder whose children have not arrived, on its own row."""
        imgui.same_line()
        imgui.text_disabled("loading...")

    def _flat_leaf(self, node: TreeNode, label: str) -> bool:
        """Draw a leaf of a flat tree as a selectable row; return whether clicked."""
        selected = self._is_selected(node)
        with RowLook.coloured(node), RowLook.lit(selected=selected):
            clicked, _ = imgui.selectable(label, selected)
        self._follow().reveal(node)
        RowLook.tell_if_cut(node, 0.0)
        return clicked

    def _node_flags(self, node: TreeNode) -> int:
        """Return the ImGui flags for ``node``: its shape plus its selection."""
        flags = self._ROW | (self._SELECTED if self._is_selected(node) else 0)
        if not node.has_arrow():
            return flags | self._LEAF | self._NO_PUSH
        if self._elem.flat or node.children_state == "unloaded":
            return flags | self._NO_PUSH | self._BRANCH
        return flags | self._BRANCH

    def _is_selected(self, node: TreeNode) -> bool:
        """Report whether the Hub's selection holds ``node``."""
        return bool(node.id) and node.id in self._elem.selected_node_ids

    def _select(self, node: TreeNode) -> None:
        """Announce a click on ``node`` to the Hub; a node without an id is silent."""
        if not node.id:
            return
        scene = self._factory.popups.scene
        self._elem.fire(
            NodeSelected(
                scene_id=SceneId(scene.local),
                element_id=ElementId(self._elem.id),
                owner_id=ClientId("__display__"),
                node_id=node.id,
                hub_token=scene.hub.wire_token,
            )
        )

    def _toggled(self, node: TreeNode, *, is_open: bool) -> None:
        """Announce a toggle of ``node`` to the Hub whose frame is painting it."""
        scene = self._factory.popups.scene
        self._elem.fire(
            NodeToggled(
                scene_id=SceneId(scene.local),
                element_id=ElementId(self._elem.id),
                owner_id=ClientId("__display__"),
                node_id=node.id,
                open_=is_open,
                hub_token=scene.hub.wire_token,
            )
        )

    @staticmethod
    def _node_key(node: TreeNode, index: int) -> str:
        """Stable ``id`` when set (so expand state follows a reorder), else position.

        ImGui hashes only what follows a ``###``, so ``#`` is escaped: two ids that
        differ before a ``###`` must not share a scope.
        """
        if not node.id:
            return f"pos:{index}"
        return "id:" + node.id.replace("%", "%25").replace("#", "%23")
