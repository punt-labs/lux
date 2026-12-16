"""The tree's branch-open arbiter — hold each toggle until the Hub agrees.

The Hub owns every branch's open state (DES-046) and the Display writes it into
ImGui on each frame. A user toggle reaches the Hub a round trip later, and until
the confirming re-push lands the Hub still holds the old value: writing it back
would snap the branch shut the frame after the click. The arbiter keeps the open
state each fired toggle asked for, per branch, and returns it while it is
outstanding and the Hub's value otherwise.

A branch's toggle is released when the Hub's value for that branch equals it, when
the branch no longer exists, when the evicted-interaction compensation gives up
the toggle (``NodeOpenPending.release``), or on the first scene push after the
branch's last toggle left the display: the Hub owns expansion, and that push
carries its decision, whether the branch is painted or not. A push before the last
toggle left says nothing about it. The same value decides the fire,
as for a collapsing header (``HeaderOpenArbiter``): the renderer fires when ImGui
reports a state other than the one it was asked for, so a toggle fires exactly
once.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.tree_nodes import TreeNodes

__all__ = ["NodeOpenArbiter"]


@final
class NodeOpenArbiter:
    """Arbitrate a tree's branch open states across the click-to-re-push window."""

    _pending: NodeOpenPending
    __slots__ = ("_pending",)

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._pending = NodeOpenPending(state, element_id)
        return self

    def drop_gone(self, nodes: TreeNodes) -> None:
        """Drop the pending toggle of every branch ``nodes`` no longer has.

        A tree with nothing held is not asked anything, so painting it costs nothing.
        """
        self._pending.keep_branches_of(nodes)

    def effective_open(self, node_id: str, *, authoritative: bool) -> bool:
        """Return the open state ``node_id`` must render this frame."""
        return self._pending.confirm(node_id, authoritative=authoritative)

    def note_pending(self, node_id: str, *, is_open: bool) -> None:
        """Record the open state just fired for ``node_id``."""
        self._pending.hold(node_id, is_open=is_open)
