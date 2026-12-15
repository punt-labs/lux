"""The tree's branch-open arbiter — hold each toggle across the re-push.

The Hub owns every branch's open state (DES-046) and the Display writes it into
ImGui on each frame. A user toggle reaches the Hub a round trip later, and until
the confirming re-push lands the Hub still holds the old value: writing it back
would snap the branch shut the frame after the click. The arbiter keeps the open
state each fired toggle asked for, per branch, in one per-tree ``WidgetState``
slot, and returns it while it is outstanding and the Hub's value otherwise.

The slot lasts until the Hub next speaks: it takes a per-render-session suffix,
which a re-push clears, and a lost toggle is cleared by the evicted-interaction
compensation. The same value decides the fire, as for a collapsing header
(``HeaderOpenArbiter``): the renderer fires when ImGui reports a state other than
the one it was asked for, so a toggle fires exactly once.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Self, cast, final

from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["NodeOpenArbiter"]


@final
class NodeOpenArbiter:
    """Arbitrate a tree's branch open states across the click-to-re-push window."""

    _state: WidgetState
    _key: str
    __slots__ = ("_key", "_state")

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = f"{element_id}{WidgetState.NODE_OPEN_PENDING_SUFFIX}"
        return self

    def effective_open(self, node_path: str, *, authoritative: bool) -> bool:
        """Return the open state ``node_path`` must render this frame."""
        pending = cast("Mapping[str, bool]", self._state.get(self._key, {}))
        return pending.get(node_path, authoritative)

    def note_pending(self, node_path: str, *, is_open: bool) -> None:
        """Record the open state just fired for ``node_path``."""
        pending = cast("Mapping[str, bool]", self._state.get(self._key, {}))
        self._state.set(self._key, {**pending, node_path: is_open})
