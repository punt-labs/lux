"""What an evicted interaction owes the display — the optimism it must give up.

An interaction the display's pending buffer evicts — aged out, or pushed past the
count cap — never reaches the Hub, so no answer for it will ever arrive. Any state
the display latched when it fired would then render forever against an unchanged
Hub: a modal held shut, a table row held selected, a header held open. Eviction is
behaviourally a rejection that never got said, and the reconciliation models give
a rejection one meaning — clear the optimistic slot, and the next frame renders
the Hub's value (``docs/specs/header_toggle_reconciliation.tex``, invariants 4 and 5:
the pending value is held only while a gesture is outstanding, and once no gesture
is outstanding what is shown is the Hub's).

Each interaction kind that latches display-side state names its slots in one
``SlotCompensation``. A kind that latches nothing — a button click, whose whole
effect is Hub-side — takes ``NullCompensation`` and does nothing.
``CompensationTable`` maps the wire ``event_kind`` to the right one, so the
compensating leg reads a value rather than branching on a tag, and a new
interactive kind is one more entry rather than one more branch.
"""

from __future__ import annotations

import logging
from typing import (
    TYPE_CHECKING,
    ClassVar,
    Protocol,
    Self,
    cast,
    final,
    runtime_checkable,
)

from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.messages.remote_invocation import (
        RemoteEventHandlerInvocation,
    )

logger = logging.getLogger(__name__)

__all__ = [
    "Compensation",
    "CompensationTable",
    "NodeOpenCompensation",
    "NullCompensation",
    "SlotCompensation",
]


@runtime_checkable
class Compensation(Protocol):
    """What one interaction kind owes the widget state it latched.

    The parameters are positional-only so an implementation that needs neither
    is free to name them as the unused arguments they are.
    """

    def revert(self, ws: WidgetState, event: RemoteEventHandlerInvocation, /) -> None:
        """Give up the optimism the lost ``event`` was speaking for."""
        ...

    def subject(self, event: RemoteEventHandlerInvocation, /) -> str:
        """Name what ``event`` addresses within its element; ``""`` for all of it.

        Two interactions continue one gesture only when they share a subject: a
        loss on one branch of a tree is not spoken for by a toggle of another.
        """
        ...

    def left(self, ws: WidgetState, event: RemoteEventHandlerInvocation, /) -> None:
        """Note that ``event`` left the buffer: sent to its Hub, or superseded."""
        ...


@final
class NullCompensation:
    """The compensation of a kind that latches nothing (PY-DP-9 Null Object)."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def revert(self, _ws: WidgetState, _event: RemoteEventHandlerInvocation, /) -> None:
        """Do nothing — this kind left no display-side state to unwind."""

    @staticmethod
    def subject(_event: RemoteEventHandlerInvocation, /) -> str:
        """Return ``""``: this kind addresses its whole element."""
        return ""

    @staticmethod
    def left(_ws: WidgetState, _event: RemoteEventHandlerInvocation, /) -> None:
        """Do nothing — this kind holds nothing against a send or a supersession."""


@final
class SlotCompensation:
    """The widget-state slots one interaction kind holds optimistically."""

    _what: str
    _suffixes: tuple[str, ...]
    __slots__ = ("_suffixes", "_what")

    def __new__(cls, what: str, /, *suffixes: str) -> Self:
        self = super().__new__(cls)
        self._what = what
        self._suffixes = suffixes
        return self

    def revert(self, ws: WidgetState, event: RemoteEventHandlerInvocation, /) -> None:
        """Discard every slot this kind latches, handing the element back to the Hub.

        Discarding is unconditional: a slot the widget never wrote is already in
        the state this leaves it in, and the widget reads its absence as nothing
        pending — the Hub's value.
        """
        for suffix in self._suffixes:
            ws.discard(f"{event.element_id}{suffix}")
        logger.warning(
            "cleared %s for '%s' — the interaction never reached the Hub",
            self._what,
            event.element_id,
        )

    @staticmethod
    def subject(_event: RemoteEventHandlerInvocation, /) -> str:
        """Return ``""``: these slots belong to the element as a whole."""
        return ""

    @staticmethod
    def left(_ws: WidgetState, _event: RemoteEventHandlerInvocation, /) -> None:
        """Do nothing — these slots end on the Hub's answer, not on a send."""


@final
class NodeOpenCompensation:
    """Give up the one branch toggle a lost ``node_toggled`` was holding open."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def revert(self, ws: WidgetState, event: RemoteEventHandlerInvocation, /) -> None:
        """Release the toggled branch's pending state; other branches keep theirs."""
        node_id = self.subject(event)
        if not NodeOpenPending(ws, event.element_id).release(node_id):
            return
        logger.warning(
            "cleared a tree's pending toggle of '%s' in '%s' — never reached the Hub",
            node_id,
            event.element_id,
        )

    @staticmethod
    def subject(event: RemoteEventHandlerInvocation, /) -> str:
        """Return the id of the branch the toggle addressed, ``""`` if it names none.

        It runs inside the eviction split, after the buffer has already given the
        batch up, so it must never raise: a payload it cannot read addresses no branch.
        """
        node_id = NodeOpenCompensation._node_of(event.value)
        return node_id if isinstance(node_id, str) else ""

    @staticmethod
    def _node_of(value: object) -> object:
        """Return the ``node_id`` a toggle payload carries, or ``None``."""
        return (
            cast("dict[str, object]", value).get("node_id")
            if isinstance(value, dict)
            else None
        )

    @classmethod
    def left(cls, ws: WidgetState, event: RemoteEventHandlerInvocation, /) -> None:
        """Count one toggle out of the buffer; the last starts the clock."""
        NodeOpenPending(ws, event.element_id).toggle_left(cls.subject(event))


@final
class CompensationTable:
    """What each interaction kind owes when its interaction is lost."""

    # Keyed by the wire ``event_kind``. An invocation carries none for a kind
    # that declared none, and a kind that latches nothing is simply absent; both
    # miss and take the null compensation, which is why the key type admits None.
    _BY_KIND: ClassVar[Mapping[str | None, Compensation]] = {
        "row_selection_changed": SlotCompensation(
            "a table's pending selection",
            WidgetState.ROW_SELECTION_PENDING_SUFFIX,
            WidgetState.ROW_SELECTION_HONOURED_SUFFIX,
        ),
        "node_toggled": NodeOpenCompensation(),
        "header_toggled": SlotCompensation(
            "a header's pending toggle",
            WidgetState.HEADER_OPEN_PENDING_SUFFIX,
        ),
        "tab_changed": SlotCompensation(
            "a tab bar's pending switch",
            WidgetState.PENDING_SUFFIX,
            WidgetState.HONOURED_SUFFIX,
        ),
        # Only the commit-echo pair: the buffer and its editing flag are the
        # user's live keystrokes, not optimism about the Hub, and a commit lost
        # in flight must not wipe what is being typed now.
        "value_changed": SlotCompensation(
            "an edit's committed value",
            WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX,
            WidgetState.CONTINUOUS_EDIT_COMMIT_HUB_SUFFIX,
            WidgetState.CONTINUOUS_EDIT_IDLE_SUFFIX,
            WidgetState.CONTINUOUS_EDIT_DROPPED_SUFFIX,
            WidgetState.CONTINUOUS_EDIT_WARNED_SUFFIX,
        ),
    }
    _NOTHING_LATCHED: ClassVar[Compensation] = NullCompensation()

    @classmethod
    def for_kind(cls, event_kind: str | None) -> Compensation:
        """Return what an evicted ``event_kind`` owes the display's replica."""
        return cls._BY_KIND.get(event_kind, cls._NOTHING_LATCHED)
