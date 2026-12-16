"""What an evicted interaction owes the display — the optimism it must give up.

An interaction the display's pending buffer evicts — aged out, or pushed past the
count cap — never reaches the Hub, so no answer for it will ever arrive. Any state
the display latched when it fired would then render forever against an unchanged
Hub: a modal held shut, a table row held selected, a header held open. Eviction is
behaviourally a rejection that never got said, and the reconciliation models give
a rejection one meaning — clear the optimistic slot, and the next frame renders
the Hub's value (``docs/header_toggle_reconciliation.tex``, invariants 4 and 5:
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
from typing import TYPE_CHECKING, ClassVar, Protocol, Self, final, runtime_checkable

from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.node_toggle_interaction import NodeToggled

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

    def sent(self, ws: WidgetState, event: RemoteEventHandlerInvocation, /) -> None:
        """Note that ``event`` left the display for its Hub."""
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
    def sent(_ws: WidgetState, _event: RemoteEventHandlerInvocation, /) -> None:
        """Do nothing — this kind holds nothing against a send."""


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
    def sent(_ws: WidgetState, _event: RemoteEventHandlerInvocation, /) -> None:
        """Do nothing — these slots end on the Hub's answer, not a send."""


@final
class NodeOpenCompensation:
    """Give up the one branch toggle a lost ``node_toggled`` was holding open."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def revert(self, ws: WidgetState, event: RemoteEventHandlerInvocation, /) -> None:
        """Release the toggled branch's pending state; other branches keep theirs."""
        toggled = self._toggled(event)
        NodeOpenPending(ws, event.element_id).release(toggled.node_id)
        logger.warning(
            "cleared a tree's pending toggle of '%s' in '%s' — never reached the Hub",
            toggled.node_id,
            event.element_id,
        )

    @classmethod
    def subject(cls, event: RemoteEventHandlerInvocation, /) -> str:
        """Return the id of the branch the toggle addressed."""
        return cls._toggled(event).node_id

    @classmethod
    def sent(cls, ws: WidgetState, event: RemoteEventHandlerInvocation, /) -> None:
        """Start the clock on the branch's hold: a later push answers it."""
        toggled = cls._toggled(event)
        NodeOpenPending(ws, event.element_id).mark_sent(
            toggled.node_id, is_open=toggled.open
        )

    @staticmethod
    def _toggled(event: RemoteEventHandlerInvocation) -> NodeToggled:
        """Decode the toggle an invocation carries.

        The Display wrote this invocation, so a payload without a scene or with a
        malformed value is a bug: it raises.
        """
        if event.scene_id is None:
            msg = f"a node_toggled invocation for '{event.element_id}' has no scene_id"
            raise ValueError(msg)
        return NodeToggled.from_wire(
            scene_id=SceneId(event.scene_id),
            element_id=ElementId(event.element_id),
            owner_id=ClientId(""),  # not carried by an invocation; unused here
            value=event.value,
        )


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
        ),
    }
    _NOTHING_LATCHED: ClassVar[Compensation] = NullCompensation()

    @classmethod
    def for_kind(cls, event_kind: str | None) -> Compensation:
        """Return what an evicted ``event_kind`` owes the display's replica."""
        return cls._BY_KIND.get(event_kind, cls._NOTHING_LATCHED)
