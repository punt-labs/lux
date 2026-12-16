"""Route queued display interactions only to their owning Hub.

What cannot be delivered is reported back; ``EvictionCompensator`` gives up its
display-side optimism.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import TYPE_CHECKING, Literal, Self

from punt_lux.display.evicted_compensation import CompensationTable
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.kernel.tracing import trace

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.client_sender import ClientSender
    from punt_lux.display.replica import SceneReplica
    from punt_lux.display.socket_server import SocketListener
    from punt_lux.wire.model import RemoteEventHandlerInvocation

logger = logging.getLogger(__name__)

__all__ = ["InteractionDelivery"]

# _deliver_one's outcome: sent; dropped (unroutable -- compensate); deferred
# (Hub absent this instant, perhaps mid-reconnect -- hold without stalling);
# blocked (send budget/socket -- stop the line, retry next frame).
type _SendOutcome = Literal["sent", "dropped", "deferred", "blocked"]
# deliver's report: events to drop from the buffer, then the unroutable subset.
type _Events = tuple[RemoteEventHandlerInvocation, ...]
type _DeliveryReport = tuple[_Events, _Events]


class InteractionDelivery:
    """Send queued display interactions to their owning Hub client.

    Stateless across frames — holds only the collaborators it routes through.
    The display calls :meth:`deliver` each flush.
    """

    _socket_listener: SocketListener
    _sender: ClientSender
    _scenes: SceneReplica

    def __new__(
        cls,
        *,
        socket_listener: SocketListener,
        sender: ClientSender,
        scenes: SceneReplica,
    ) -> Self:
        self = super().__new__(cls)
        self._socket_listener = socket_listener
        self._sender = sender
        self._scenes = scenes
        return self

    @staticmethod
    def stamped(
        event: RemoteEventHandlerInvocation, scene_id: str | None
    ) -> RemoteEventHandlerInvocation:
        """Return ``event`` carrying its scene.

        A menu-sourced event carries its own routing hint (``hub_token``) and no
        scene; stamping one on would make it look scene-owned and defeat that
        routing, so it is left as it is. A branch toggle names state in one scene's
        widget state, and a correct render always paints inside a scene, so one
        with none is a defect: nothing downstream could hold, send or revert it.

        Raises:
            ProgrammerError: A ``node_toggled`` has no scene.
        """
        if event.scene_id is None and event.hub_token is None:
            event = dataclasses.replace(event, scene_id=scene_id)
        if event.event_kind == "node_toggled" and event.scene_id is None:
            msg = f"a node_toggled from '{event.element_id}' has no scene"
            raise ProgrammerError(msg)
        logger.debug(
            "stamped element_id=%s action=%s scene_id=%s",
            event.element_id,
            event.action,
            event.scene_id,
        )
        return event

    @trace
    def deliver(
        self, events: Sequence[RemoteEventHandlerInvocation]
    ) -> _DeliveryReport:
        """Send queued interactions within the frame budget and report what was lost.

        ``blocked`` stops the line (retry next frame); ``deferred`` is skipped and kept
        (its Hub may be mid-reconnect); ``dropped`` is given up now.
        """
        removed: list[RemoteEventHandlerInvocation] = []
        dropped: list[RemoteEventHandlerInvocation] = []
        for event in events:
            match self._deliver_one(event):
                case "sent":
                    removed.append(event)
                    self._note_sent(event)
                case "dropped":
                    removed.append(event)
                    dropped.append(event)
                case "deferred":
                    continue
                case "blocked":
                    break
        return tuple(removed), tuple(dropped)

    def _deliver_one(self, event: RemoteEventHandlerInvocation) -> _SendOutcome:
        """Resolve one event's target and send it -- never a broadcast."""
        owner_fd = self._resolve_target(event)
        if owner_fd is None:
            return self._unresolved(event)
        target = self._socket_listener.fd_to_client.get(owner_fd)
        if target is None:
            return "blocked"
        if not self._sender.send_to_client(target, event):
            return "blocked"
        return "sent"

    def _note_sent(self, event: RemoteEventHandlerInvocation) -> None:
        """Tell the event's kind it has left, so a hold on it can end with a push."""
        ws = (
            self._scenes.widget_state_for(event.scene_id, hub_token=event.hub_token)
            if event.scene_id
            else None
        )
        if ws is not None:
            CompensationTable.for_kind(event.event_kind).left(ws, event)

    @staticmethod
    def _unresolved(event: RemoteEventHandlerInvocation) -> _SendOutcome:
        """Classify an interaction with no live target.

        An event whose Hub token did not resolve -- a menu click or a popup close --
        may be mid-reconnect: ``deferred``, so the bounded buffer holds it for the
        reconnect window. Everything else -- a scene gone from the replica, an event
        naming no target -- is ``dropped``.
        """
        if event.hub_token is not None:
            return "deferred"
        return "dropped"

    def _resolve_target(self, event: RemoteEventHandlerInvocation) -> int | None:
        """Resolve the Hub named by the interaction token, else the scene owner.

        A token names one Hub unambiguously. A scene id does not: two Hubs can hold
        the same local id, and the flattened scene map keeps one of them.
        """
        if event.hub_token is not None:
            return self._socket_listener.fd_for_hub_token(event.hub_token)
        if event.scene_id:
            return self._scenes.scene_to_owner.get(event.scene_id)
        return None
