"""A tree's outstanding branch toggles, held per node id in one widget-state slot."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.kernel.connection_timing import CONNECTION_TIMING

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.tree_nodes import TreeNodes

logger = logging.getLogger(__name__)

__all__ = ["NodeOpenPending"]


@final
@dataclass(frozen=True, slots=True)
class _Hold:
    """The open state the latest toggle asked for, and how far the toggles got."""

    is_open: bool
    # When the hold began, on the injected monotonic clock: the backstop for a
    # hold whose toggle never reports leaving the buffer.
    held_at: float
    # Toggles fired for the branch still in the display's buffer. They leave in the
    # order they were fired, so the hold is sent only when the last one has left.
    unsent: int = 1
    # False while a toggle is still buffered, so no push can carry the Hub's
    # answer to the latest one yet.
    is_sent: bool = False

    def buffered(self, *, is_open: bool, now: float) -> Self:
        """Return the hold after another toggle to ``is_open`` entered the buffer."""
        return replace(
            self, is_open=is_open, held_at=now, unsent=self.unsent + 1, is_sent=False
        )

    def left(self) -> Self:
        """Return the hold after one buffered toggle left; the last one starts it."""
        unsent = self.unsent - 1
        return replace(self, unsent=unsent, is_sent=unsent <= 0)

    def is_answered(self, *, in_sent: bool) -> bool:
        """Report whether a push since the send has emptied the sent record."""
        return self.is_sent and not in_sent

    def is_stale(self, now: float) -> bool:
        """Report whether an unsent hold outlived the buffer that should send it."""
        return not self.is_sent and self.age(now) > CONNECTION_TIMING.hold_backstop

    def age(self, now: float) -> float:
        """Return the seconds since the hold began."""
        return now - self.held_at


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
    _element_id: str
    _key: str
    _clock: Callable[[], float]
    __slots__ = ("_clock", "_element_id", "_key", "_state")

    def __new__(
        cls,
        state: WidgetState,
        element_id: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._element_id = element_id
        self._key = f"{element_id}{WidgetState.NODE_OPEN_PENDING_SUFFIX}"
        self._clock = clock
        return self

    def confirm(self, node_id: str, *, authoritative: bool) -> bool:
        """Return the open state to render; release the hold once it is answered."""
        hold = self._live(node_id)
        if hold is None:
            self.release(node_id)  # answered or stale: the slot is spent
            return authoritative
        if hold.is_open == authoritative and hold.is_sent:
            self.release(node_id)
        return hold.is_open

    def hold(self, node_id: str, *, is_open: bool) -> None:
        """Record the open state just fired for ``node_id``; it is not yet sent."""
        held = self._held().get(node_id)
        now = self._clock()
        hold = (
            _Hold(is_open, now)
            if held is None
            else held.buffered(is_open=is_open, now=now)
        )
        self._write({**self._held(), node_id: hold})

    def toggle_left(self, node_id: str) -> None:
        """Note that one toggle of ``node_id`` left the buffer, sent or superseded.

        Only when the last buffered toggle has left does a push carry the Hub's
        answer to the one the hold speaks for.
        """
        held = self._held().get(node_id)
        if held is not None and not held.is_sent:
            left = held.left()
            self._write({**self._held(), node_id: left})
            if left.is_sent:
                slot = f"{self._key}_sent"  # a push discards it: the Hub answered
                self._state.set(slot, (*self._state.get(slot, ()), node_id))

    def release(self, node_id: str) -> bool:
        """Forget ``node_id``'s toggle; return whether there was one to forget."""
        held = self._held()
        if node_id not in held:
            return False
        self._write({k: v for k, v in held.items() if k != node_id})
        return True

    def keep_branches_of(self, nodes: TreeNodes) -> None:
        """Forget the toggle of every branch ``nodes`` no longer has.

        A tree with nothing held is not asked anything, so painting it costs nothing.
        """
        held = self._held()
        kept = {k: v for k, v in held.items() if nodes.is_branch(k)}
        if len(kept) != len(held):
            self._write(kept)

    def _live(self, node_id: str) -> _Hold | None:
        """Return ``node_id``'s hold unless a push answered it or it went stale."""
        held = self._held().get(node_id)
        sent = self._state.get(f"{self._key}_sent", ())
        if held is None or held.is_answered(in_sent=node_id in sent):
            return None
        now = self._clock()
        if held.is_stale(now):
            self._warn_stale(node_id, held.age(now))
            return None
        return held

    def _warn_stale(self, node_id: str, age: float) -> None:
        """Log the hold the backstop ended; the caller releases it, so once."""
        logger.warning(
            "no send or eviction reported for the toggle of '%s' in '%s' after %.1fs",
            node_id,
            self._element_id,
            age,
        )

    def _write(self, held: Mapping[str, _Hold]) -> None:
        if held:
            self._state.set(self._key, dict(held))
        else:
            self._state.discard(self._key)

    def _held(self) -> Mapping[str, _Hold]:
        return cast("Mapping[str, _Hold]", self._state.get(self._key, {}))
