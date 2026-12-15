"""A tree's outstanding branch toggles, held per node id in one widget-state slot."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Self, cast, final

from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["NodeOpenPending"]


@final
class NodeOpenPending:
    """The open state each toggled branch of one tree asked for, until settled.

    Keyed by the node's own id, which is unique within a tree. The slot is not a
    per-render-session one: a push that confirms one branch must leave the others'
    toggles standing.
    """

    _state: WidgetState
    _key: str
    __slots__ = ("_key", "_state")

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = f"{element_id}{WidgetState.NODE_OPEN_PENDING_SUFFIX}"
        return self

    def get(self, node_id: str, *, default: bool) -> bool:
        """Return the state ``node_id``'s toggle asked for, else ``default``."""
        return self._held().get(node_id, default)

    def confirm(self, node_id: str, *, authoritative: bool) -> bool:
        """Return the open state to render; release the hold once the Hub agrees."""
        asked = self.get(node_id, default=authoritative)
        if asked == authoritative:
            self.release(node_id)
        return asked

    def hold(self, node_id: str, *, is_open: bool) -> None:
        """Record the open state just fired for ``node_id``."""
        self._state.set(self._key, {**self._held(), node_id: is_open})

    def release(self, node_id: str) -> None:
        """Forget ``node_id``'s toggle; a branch with none pending is untouched."""
        held = self._held()
        if node_id in held:
            self._write({k: v for k, v in held.items() if k != node_id})

    def keep_only(self, node_ids: Collection[str]) -> None:
        """Forget the toggle of every branch not in ``node_ids``."""
        held = self._held()
        kept = {k: v for k, v in held.items() if k in node_ids}
        if len(kept) != len(held):
            self._write(kept)

    def _write(self, held: Mapping[str, bool]) -> None:
        if held:
            self._state.set(self._key, dict(held))
        else:
            self._state.discard(self._key)

    def _held(self) -> Mapping[str, bool]:
        return cast("Mapping[str, bool]", self._state.get(self._key, {}))
