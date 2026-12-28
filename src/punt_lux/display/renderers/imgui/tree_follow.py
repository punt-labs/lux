"""TreeFollow — bring a newly selected tree row into view, once."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.wire.model.elements.tree_node import TreeNode

__all__ = ["TreeFollow"]


@final
class TreeFollow:
    """Which row of one tree still has to be scrolled to.

    Only a change of selection asks for a scroll, so a person who scrolls away
    from the selected row is left where they are. A row the person clicked is
    under their pointer already, so its selection coming back asks for none.
    """

    # A selection inside a folder that stays shut is never painted. It is given
    # up after these frames, so opening the folder later does not jump.
    _PATIENCE: ClassVar[int] = 6

    _seen: frozenset[str]
    _wanted: frozenset[str]
    _frames: int
    _clicked: frozenset[str]  # rows clicked whose selection is still to come back
    __slots__ = ("_clicked", "_frames", "_seen", "_wanted")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._seen = frozenset()
        self._wanted = frozenset()
        self._frames = 0
        self._clicked = frozenset()
        return self

    @classmethod
    def of(cls, state: WidgetState, element_id: str) -> TreeFollow:
        """Return the tree's follow record, which outlives a re-sent scene."""
        key = f"{element_id}{WidgetState.TREE_FOLLOW_SUFFIX}"
        found = state.get(key)
        if isinstance(found, TreeFollow):
            return found
        made = cls()
        state.set(key, made)
        return made

    def observe(self, selected: frozenset[str]) -> None:
        """Start a frame: ask for any row newly selected, unless it was clicked."""
        if new := selected - self._seen:
            self._wanted, self._frames = new - self._clicked, 0
            # A selection nobody clicked means the program has moved on.
            self._clicked = frozenset() if self._wanted else self._clicked - new
        self._seen = selected
        if self._wanted:
            self._frames += 1
            if self._frames > self._PATIENCE:
                self._wanted = frozenset()

    def clicked(self, node_id: str) -> None:
        """Note a click on a row, whose selection is the program's to send back."""
        if node_id not in self._seen:
            self._clicked |= {node_id}

    def rearm(self) -> None:
        """Treat the selection as new: the rows it was in are coming back."""
        self._seen = frozenset()

    def unseen(
        self, nodes: Sequence[TreeNode], span: tuple[int, int]
    ) -> tuple[int, ...]:
        """Return the offsets in ``nodes[span]`` of rows to submit though unseen."""
        if not self._wanted:
            return ()
        start, stop = span
        return tuple(
            i - start for i in range(start, stop) if nodes[i].id in self._wanted
        )

    def reveal(self, node: TreeNode) -> None:
        """Scroll up or down to the row just submitted, if wanted and out of view.

        Never sideways: that would cut the start off every other name, and
        nothing would bring them back.
        """
        if node.id not in self._wanted or self._is_unsettled():
            return
        self._wanted = frozenset()
        view = imgui.internal.get_current_window().inner_clip_rect
        top, bottom = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        if top.y < view.min.y or bottom.y > view.max.y:
            imgui.set_scroll_here_y(0.5)

    @staticmethod
    def _is_unsettled() -> bool:
        """Report a window with no settled size yet to judge "in view" by."""
        frame = imgui.internal.get_current_window().root_window
        return imgui.is_window_appearing() or frame.auto_fit_frames_y > 0
