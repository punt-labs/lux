"""TreeFilter — the box above a tree and the flat list of leaves it finds."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import ImVec4, imgui

from punt_lux.display.renderers._color import parse_hex_color
from punt_lux.display.renderers.cut_text import CutText
from punt_lux.display.renderers.imgui.tree_rows import RowLook, TreeRows
from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.renderers.imgui.tree_rows import LeafRow
    from punt_lux.wire.model.elements.tree import TreeElement
    from punt_lux.wire.model.elements.tree_node import TreeNode

__all__ = ["MatchRow", "TreeFilter"]


@final
class TreeFilter:
    """One tree's filter: the typed text and the leaves it was matched against.

    It lives in the widget state, so a program that sends the tree again does
    not take the text away from the person typing it.
    """

    # A tree given no room at all still shows this many rows of its list.
    _LEAST_ROWS: ClassVar[int] = 3
    # The rows asked for where no room is given: beside what follows the tree,
    # and in a frame that is still sizing itself to its content.
    _NATURAL_ROWS: ClassVar[int] = 20
    # Below the tallest such a frame may be, so what is asked for is also given.
    _NATURAL_SHARE: ClassVar[float] = 0.5

    _text: str
    _rows: TreeRows
    _roots: tuple[TreeNode, ...]
    _height: float
    __slots__ = ("_height", "_roots", "_rows", "_text")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._text = ""
        self._rows = TreeRows(())
        self._roots = ()
        self._height = 0.0
        return self

    @classmethod
    def of(cls, state: WidgetState, element_id: str) -> TreeFilter:
        """Return the tree's filter, which outlives a re-sent scene."""
        key = f"{element_id}{WidgetState.TREE_FILTER_SUFFIX}"
        found = state.get(key)
        if isinstance(found, TreeFilter):
            return found
        made = cls()
        state.set(key, made)
        return made

    @property
    def filtering(self) -> bool:
        """Report whether the box holds text, so the list stands for the tree."""
        return bool(self._text.strip())

    def paint_box(self, elem: TreeElement, select: Callable[[TreeNode], None]) -> None:
        """Draw the box; Enter selects the first leaf found and Escape empties it."""
        # Read once for each tree sent, not on the first key, which must be fast.
        self._roots = elem.nodes
        if not self._rows.covers(elem.nodes):
            self._rows = TreeRows(elem.nodes)
        imgui.set_next_item_width(-1.0)
        # Escape would otherwise only undo the last edit.
        flags = imgui.InputTextFlags_.escape_clears_all.value
        _, self._text = imgui.input_text_with_hint(
            "##filter", "Filter", self._text, flags
        )
        entered = imgui.is_item_deactivated() and (
            imgui.is_key_pressed(imgui.Key.enter)
            or imgui.is_key_pressed(imgui.Key.keypad_enter)
        )
        if entered and self.filtering and (found := self._rows.matching(self._text)):
            select(found[0].node)
        if self._text and self._escaped_from_the_rows():
            self._text = ""

    def paint_matches(
        self, selected: frozenset[str], select: Callable[[TreeNode], None]
    ) -> None:
        """Draw the leaves found, name first and folder dimmed."""
        found = self._rows.matching(self._text)
        if not found:
            imgui.text_disabled("No matches.")
            return
        clipper = imgui.ListClipper()
        clipper.begin(len(found))
        while clipper.step():
            for i in range(clipper.display_start, clipper.display_end):
                imgui.push_id(i)
                marked = found[i].node.id in selected
                if MatchRow(found[i]).paint(selected=marked):
                    select(found[i].node)
                imgui.pop_id()

    def begin_rows(self, *, fills: bool) -> None:
        """Open the region that scrolls under the box, as tall as its rows need.

        The list and the tree are separate regions, so the tree keeps its place
        while the person filters.

        Args:
            fills: Nothing is painted after the tree, so it may take the room left.
        """
        most = self._most(fills=fills)
        # The matches stand where the tree stood, so nothing around them moves as
        # the person types, and a content-sized frame does not shrink and stay so.
        least = min(self._height, most) if self.filtering else 0.0
        imgui.set_next_window_size_constraints(
            imgui.ImVec2(0.0, least), imgui.ImVec2(imgui.FLT_MAX, most)
        )
        window = imgui.internal.get_current_window().root_window
        always = window.flags & imgui.WindowFlags_.always_auto_resize.value
        if window.auto_fit_frames_x > 0 or always:
            # A region does not ask its frame for width, so the names ask here.
            imgui.dummy(imgui.ImVec2(self._widest(self._roots), 0.0))
        # A match is shortened to fit; only the tree scrolls sideways.
        sideways = imgui.WindowFlags_.horizontal_scrollbar.value
        imgui.begin_child(
            "##matches" if self.filtering else "##tree",
            child_flags=imgui.ChildFlags_.auto_resize_y.value,
            window_flags=0 if self.filtering else sideways,
        )

    @classmethod
    def _widest(cls, nodes: tuple[TreeNode, ...]) -> float:
        """Return the width of the widest row the tree shows, its scrollbar included."""
        step = imgui.get_style().indent_spacing
        edge = imgui.get_tree_node_to_label_spacing()
        edge += imgui.get_style().scrollbar_size
        widest = 0.0
        for node in nodes:
            width = edge + imgui.calc_text_size(node.label).x
            if node.open and node.children:
                width = max(width, step + cls._widest(node.children))
            widest = max(widest, width)
        return widest

    def end_rows(self) -> None:
        """Close the region, remembering how tall the tree stood in it."""
        imgui.end_child()
        if not self.filtering:
            self._height = imgui.get_item_rect_size().y

    def _most(self, *, fills: bool) -> float:
        """Return the tallest the rows may be before they scroll."""
        line = imgui.get_text_line_height_with_spacing()
        share = imgui.get_main_viewport().work_size.y * self._NATURAL_SHARE
        natural = min(line * self._NATURAL_ROWS, share)
        if not fills:
            return natural
        room = imgui.get_content_region_avail().y
        window = imgui.internal.get_current_window().root_window
        always = imgui.WindowFlags_.always_auto_resize.value
        if window.auto_fit_frames_y > 0 or window.flags & always:
            # The room is what the frame is about to be sized from, so ask. What
            # is above the tree counts too, or the frame could not give it all.
            room = max(room, min(natural, share - imgui.get_cursor_pos_y()))
        return max(room, line * self._LEAST_ROWS)

    @staticmethod
    def _escaped_from_the_rows() -> bool:
        """Report an Escape pressed on this frame that nothing else has a claim to.

        The box handles its own while it has the keyboard. Clicking a row or
        pressing Enter takes the keyboard away with the text still there.
        """
        if imgui.is_any_item_active() or imgui.is_popup_open(
            "", imgui.PopupFlags_.any_popup.value
        ):
            return False
        focus = imgui.FocusedFlags_.root_and_child_windows.value
        return imgui.is_window_focused(focus) and imgui.is_key_pressed(
            imgui.Key.escape, repeat=False
        )


@final
class MatchRow:
    """One leaf found: its name, then as much of its folder as has room."""

    _row: LeafRow
    __slots__ = ("_row",)

    def __new__(cls, row: LeafRow) -> Self:
        self = super().__new__(cls)
        self._row = row
        return self

    def paint(self, *, selected: bool) -> bool:
        """Draw the row, telling its whole path on hover if any of it is missing."""
        width = imgui.get_content_region_avail().x
        name = imgui.calc_text_size(self._row.node.label).x
        room = width - name - imgui.get_style().item_spacing.x
        folder = CutText(self._row.folder).fitted(room)
        with RowLook.lit(selected=selected):
            clicked, _ = imgui.selectable("##row", selected)
        if folder != self._row.folder or name > width:
            path = "/".join(filter(None, (self._row.folder, self._row.node.label)))
            CutText(path).tell_on_hover()
        imgui.same_line(0.0, 0.0)
        self._paint_name()
        if folder:
            imgui.same_line()
            imgui.text_disabled(folder)
        return clicked

    def _paint_name(self) -> None:
        color = parse_hex_color(self._row.node.color) if self._row.node.color else None
        if color is None:
            imgui.text(self._row.node.label)
        else:
            imgui.text_colored(ImVec4(*color), self._row.node.label)
