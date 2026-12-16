"""Route queued display interactions only to their owning Hub.

What cannot be delivered is reported back; ``EvictionCompensator`` gives up its
display-side optimism.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import TYPE_CHECKING, Literal, Self

from punt_lux.display.sent_interaction_notice import SentInteractionNotice
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.kernel.tracing import trace

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.client_sender import ClientSender
    from punt_lux.display.replica import SceneReplica
    from punt_lux.display.socket_server import SocketListener
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.identity import HubScopedKey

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
    _notice: SentInteractionNotice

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
        self._notice = SentInteractionNotice(scenes)
        return self

    @staticmethod
    def stamped(
        event: RemoteEventHandlerInvocation,
        scene: HubScopedKey | None,  # None: nothing is being painted
    ) -> RemoteEventHandlerInvocation:
        """Return ``event`` naming the scene and Hub that painted it.

        Two Hubs can show the same scene and element ids, so an interaction from a
        scene element carries both: delivery routes by the Hub token and a retired
        element drains only the interactions of its own Hub's scene. An event with
        a Hub token already -- a menu click, a popup close -- names its own Hub and
        no scene, and is left as it is. A branch toggle names state in one scene's
        widget state, and a correct render always paints inside a scene, so one
        with none is a defect: nothing downstream could hold, send or revert it.

        Raises:
            ProgrammerError: A ``node_toggled`` has no scene.
        """
        if event.hub_token is None and scene is not None:
            event = dataclasses.replace(
                event,
                scene_id=scene.local if event.scene_id is None else event.scene_id,
                hub_token=scene.hub.wire_token,
            )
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
                    self._notice.left(event)
                case "dropped":
                    removed.append(event)
                    dropped.append(event)
                case "deferred":
                    continue
                case "blocked":
                    break
        return tuple(removed), tuple(dropped)

    def _deliver_one(self, event: RemoteEventHandlerInvocation) -> _SendOutcome:
        """Send one event to the Hub its token names -- never a broadcast.

        A token names one Hub unambiguously; a scene id does not, since two Hubs
        can hold the same local id. An event with no token came from no scene and
        no menu: ``dropped``. One whose Hub is not connected this instant may be
        mid-reconnect: ``deferred``, so the bounded buffer holds it for the window.
        """
        if event.hub_token is None:
            return "dropped"
        owner_fd = self._socket_listener.fd_for_hub_token(event.hub_token)
        if owner_fd is None:
            return "deferred"
        target = self._socket_listener.fd_to_client.get(owner_fd)
        if target is None or not self._sender.send_to_client(target, event):
            return "blocked"
        return "sent"
