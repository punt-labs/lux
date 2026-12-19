"""Offer queued display interactions to the connection thread, and take its report.

The connection thread sends each only to its owning Hub and reports what became of
it; what cannot be delivered is compensated, which gives up its display-side
optimism.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import TYPE_CHECKING, Self

from punt_lux.display.sent_interaction_notice import SentInteractionNotice
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.kernel.tracing import trace

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.connection.delivery_report import InteractionOutcome
    from punt_lux.display.evictions import Evictions
    from punt_lux.display.handoff import Handoff
    from punt_lux.display.pending_interactions import PendingInteractions
    from punt_lux.display.replica import SceneReplica
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.identity import HubScopedKey

logger = logging.getLogger(__name__)

__all__ = ["InteractionDelivery"]


class InteractionDelivery:
    """Offer queued display interactions to their owning Hub client.

    Stateless across frames — holds only the collaborators it routes through.
    The display calls :meth:`offer_due` each flush, :meth:`apply_outcomes` per report.
    """

    _handoff: Handoff
    _notice: SentInteractionNotice

    def __new__(
        cls,
        *,
        handoff: Handoff,
        scenes: SceneReplica,
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = handoff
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

    def offer_due(self, pending: PendingInteractions, now: float) -> None:
        """Offer every interaction that is due to the connection thread, in order.

        The connection thread routes each to the Hub its token names and reports
        what became of it; until the report comes back the interaction is in
        flight and is not offered again.
        """
        due = pending.offerable(now)
        for held in due:
            self._handoff.offer(held.key, held.event.hub_token, held.event)
        pending.mark_in_flight(held.key for held in due)

    @trace
    def apply_outcomes(
        self,
        pending: PendingInteractions,
        outcomes: Sequence[InteractionOutcome],
        now: float,
    ) -> Evictions:
        """Apply the connection thread's report; return what the Hub never gets.

        A sent interaction ends the display-side hold its kind put on a widget;
        the ``Evictions`` name the dropped ones, which the caller compensates.
        """
        for event in pending.events_sent(outcomes):
            self._notice.left(event)
        return pending.apply_outcomes(outcomes, now)
