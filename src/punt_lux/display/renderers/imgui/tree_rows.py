"""A tree's rows: which a query finds, and how one looks."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import ImVec4, imgui

from punt_lux.display.renderers._color import parse_hex_color
from punt_lux.display.renderers.cut_text import CutText

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator

    from punt_lux.wire.model.elements.tree_node import TreeNode

__all__ = ["LeafRow", "RowLook", "TreeRows"]


@final
@dataclass(frozen=True, slots=True)
class LeafRow:
    """One leaf: the node, the folders above it, and its path ready to match."""

    node: TreeNode
    folder: str
    path: str

    def rank(self, name: str) -> tuple[bool, int]:
        """Return the sort key: a leaf called ``name`` first, shallowest first.

        Every other leaf ranks alike, so a stable sort leaves them as they were.
        """
        if self.node.label.casefold() != name:
            return True, 0
        return False, self.folder.count("/") + bool(self.folder)


@final
class TreeRows:
    """The leaves under one tuple of root nodes, matched without re-walking it.

    A path is the labels from the root down, so it is what the person sees and
    not an id the program chose.
    """

    _roots: tuple[TreeNode, ...]
    _rows: tuple[LeafRow, ...]
    _query: str
    _found: tuple[LeafRow, ...]
    __slots__ = ("_found", "_query", "_roots", "_rows")

    def __new__(cls, roots: tuple[TreeNode, ...]) -> Self:
        self = super().__new__(cls)
        self._roots = roots
        self._rows = tuple(cls._under(roots, ""))
        self._query = ""
        self._found = self._rows
        return self

    def covers(self, roots: tuple[TreeNode, ...]) -> bool:
        """Report whether these rows were read from this very tuple (DES-069)."""
        return roots is self._roots

    def matching(self, query: str) -> tuple[LeafRow, ...]:
        """Return the leaves whose path holds every word of ``query``, any case.

        A leaf named exactly ``query`` leads, so Enter opens the file typed.
        """
        if query != self._query:
            words = query.casefold().split()
            found = self._rows
            for word in words:
                found = tuple(row for row in found if word in row.path)
            name = query.strip().casefold()
            found = tuple(sorted(found, key=lambda row: row.rank(name)))
            self._query, self._found = query, found
        return self._found

    @classmethod
    def _under(cls, nodes: tuple[TreeNode, ...], folder: str) -> Iterator[LeafRow]:
        for node in nodes:
            path = f"{folder}/{node.label}" if folder else node.label
            if node.has_arrow():
                yield from cls._under(node.children, path)
            else:
                yield LeafRow(node, folder, path.casefold())


@final
class RowLook:
    """How a row looks: its own colour, lit when selected, a cut name told whole.

    The highlight is often the only sign of which file is open, so it takes the
    theme's link colour, thinned enough to read the name through, and hovering
    another row must not imitate it.
    """

    _ALPHA: ClassVar[float] = 0.22

    @staticmethod
    @contextmanager
    def touching() -> Generator[None]:
        """Make the enclosed tree node's row reach the rows above and below.

        A selectable takes half the spacing on each side of it, but a tree node
        is only as tall as its text, so a click between two of them hits
        nothing. Its frame is padded over that spacing instead, and the node
        must carry ``TreeNodeFlags_.frame_padding``. The text, the next row and
        the height of the content stay where they were.
        """
        style = imgui.get_style()
        spacing = style.item_spacing.y
        above = float(int(spacing * 0.5))
        window = imgui.internal.get_current_window()
        top = imgui.get_cursor_pos_y()
        screen_top = imgui.get_cursor_screen_pos().y
        lowest = window.dc.cursor_max_pos.y
        padding = imgui.ImVec2(style.frame_padding.x, spacing * 0.5)
        gap = imgui.ImVec2(style.item_spacing.x, above)
        imgui.set_cursor_pos_y(top - above)
        imgui.push_style_var(imgui.StyleVar_.frame_padding.value, padding)
        imgui.push_style_var(imgui.StyleVar_.item_spacing.value, gap)
        try:
            yield
        finally:
            imgui.pop_style_var(2)
            # The row's lower half is spacing, which the content never counted.
            most = window.dc.cursor_max_pos
            text_end = screen_top + imgui.get_font_size()
            window.dc.cursor_max_pos = imgui.ImVec2(most.x, max(lowest, text_end))

    @staticmethod
    @contextmanager
    def coloured(node: TreeNode) -> Generator[None]:
        """Paint the enclosed label in the node's own colour, if it has one."""
        color = parse_hex_color(node.color) if node.color else None
        if color is None:
            yield
            return
        imgui.push_style_color(imgui.Col_.text.value, ImVec4(*color))
        try:
            yield
        finally:
            imgui.pop_style_color()

    @classmethod
    @contextmanager
    def lit(cls, *, selected: bool) -> Generator[None]:
        """Paint the enclosed row in the selection colour when it is selected."""
        if not selected:
            yield
            return
        link = imgui.get_style_color_vec4(imgui.Col_.text_link.value)
        tint = ImVec4(link.x, link.y, link.z, cls._ALPHA)
        imgui.push_style_color(imgui.Col_.header.value, tint)
        imgui.push_style_color(imgui.Col_.header_hovered.value, tint)
        try:
            yield
        finally:
            imgui.pop_style_color(2)

    @classmethod
    def tell_if_cut(cls, node: TreeNode, indent: float) -> None:
        """Tell the last row's name whole on hover where its pane cuts it.

        Args:
            indent: From the row's left edge to where its name starts.
        """
        CutText(node.label).tell_if_clipped(imgui.get_item_rect_min().x + indent)
