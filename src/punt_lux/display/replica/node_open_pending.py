"""A tree's outstanding branch toggles, held per node id in one widget-state slot."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from typing import Self, cast, final

from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["NodeOpenPending"]


@final
@dataclass(frozen=True, slots=True)
class _Hold:
    """The open state a toggle asked for, and the push count when it was sent."""

    is_open: bool
    # ``None`` is a real state: the toggle is still in the display's buffer, so no
    # push can carry the Hub's answer to it yet.
    sent_at: int | None = None


@final
class NodeOpenPending:
    """The open state each toggled branch of one tree asked for, until answered.

    Keyed by the node's own id, which is unique within a tree. A hold ends when
    the Hub shows the value it asked for, when the toggle is lost, or on the first
    scene push after the toggle was sent: that push carries the Hub's decision,
    whatever it is. A push that predates the send says nothing about the toggle,
    so it leaves the hold standing, and a hold on a branch that is not painted
    ends the same way, read as ended the next time the branch is asked about.
    """

    _state: WidgetState
    _key: str
    __slots__ = ("_key", "_state")

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._key = f"{element_id}{WidgetState.NODE_OPEN_PENDING_SUFFIX}"
        return self

    def confirm(self, node_id: str, *, authoritative: bool) -> bool:
        """Return the open state to render; release the hold once it is answered."""
        hold = self._live(node_id)
        if hold is None or hold.is_open == authoritative:
            self.release(node_id)
            return authoritative
        return hold.is_open

    def hold(self, node_id: str, *, is_open: bool) -> None:
        """Record the open state just fired for ``node_id``; it is not yet sent."""
        self._write({**self._held(), node_id: _Hold(is_open)})

    def mark_sent(self, node_id: str, *, is_open: bool) -> None:
        """Note that the toggle to ``is_open`` left the display for the Hub.

        A newer toggle of the branch that is still buffered holds the opposite
        value and is left unsent: this one is not the toggle it speaks for.
        """
        held = self._held().get(node_id)
        if held is not None and held.is_open == is_open and held.sent_at is None:
            self._write(
                {
                    **self._held(),
                    node_id: replace(held, sent_at=self._state.generation),
                }
            )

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

    def _live(self, node_id: str) -> _Hold | None:
        """Return ``node_id``'s hold unless a push has answered it since it was sent."""
        held = self._held().get(node_id)
        if held is None:
            return None
        if held.sent_at is not None and held.sent_at < self._state.generation:
            return None
        return held

    def _write(self, held: Mapping[str, _Hold]) -> None:
        if held:
            self._state.set(self._key, dict(held))
        else:
            self._state.discard(self._key)

    def _held(self) -> Mapping[str, _Hold]:
        return cast("Mapping[str, _Hold]", self._state.get(self._key, {}))
