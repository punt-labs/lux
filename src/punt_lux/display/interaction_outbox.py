"""The Display's outgoing interactions: queued, stamped, held and offered to the Hub."""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.kernel.tracing import trace

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

    from punt_lux.display.connection.delivery_report import DeliveryReport
    from punt_lux.display.interaction_delivery import InteractionDelivery
    from punt_lux.display.pending_interactions import PendingInteractions
    from punt_lux.display.replica import SceneReplica
    from punt_lux.display.replica.retired_elements import RetiredElements
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.identity import HubScopedKey

__all__ = ["InteractionOutbox"]


@final
class InteractionOutbox:
    """Own every interaction between a click and its handoff to the connection thread.

    A click is queued stamped with the scene being painted, then held (so one the
    Hub cannot take yet is retried), then offered to its owning Hub. An element that
    leaves takes its queued and held interactions with it.
    """

    __slots__ = (
        "_current",
        "_delivery",
        "_pending",
        "_queue",
        "_record_event",
        "_scenes",
    )

    _queue: list[RemoteEventHandlerInvocation]
    _pending: PendingInteractions
    _delivery: InteractionDelivery
    _scenes: SceneReplica
    _record_event: Callable[[dict[str, Any]], None]  # the introspection log's entry
    _current: HubScopedKey | None  # PY-TS-14 OK: None outside any scene's paint

    def __new__(
        cls,
        *,
        pending: PendingInteractions,
        delivery: InteractionDelivery,
        scenes: SceneReplica,
        record_event: Callable[[dict[str, Any]], None],  # PY-TS-14 OK: log entry
    ) -> Self:
        self = super().__new__(cls)
        self._queue = []
        self._pending = pending
        self._delivery = delivery
        self._scenes = scenes
        self._record_event = record_event
        self._current = None
        return self

    @trace
    def emit(self, event: RemoteEventHandlerInvocation) -> None:
        """Stamp the painting scene and its Hub, and queue for delivery to the Hub.

        The Display dispatches no interactions locally: the ``remote_dispatch``
        handler on each element sends the invocation here, and the Hub fires the
        real handler. A menu-sourced event already carries its own routing hint
        (``hub_token``) and no scene, so the stamp is skipped whenever it is set.
        """
        # Placement belongs to the frame's explicit Hub. Never borrow the
        # painting scene's address, even if the report lacks its own.
        if event.is_placement:
            if event.hub_token:
                self._queue.append(event)
            return
        self._queue.append(self._delivery.stamped(event, self._current))

    def inputs(self) -> Iterator[RemoteEventHandlerInvocation]:
        """Yield only user actions, in the order the Display queued them."""
        return (event for event in self._queue if not event.is_placement)

    def painting(self, scene: HubScopedKey) -> None:
        """Name the scene whose elements are about to paint, for ``emit`` to stamp."""
        self._current = scene

    @contextmanager
    def stamping_as(self, scene: HubScopedKey) -> Generator[None]:
        """Stamp events emitted inside the block with ``scene``, then restore."""
        prior = self._current
        self._current = scene
        try:
            yield
        finally:
            self._current = prior

    def drain_elements(self, retired: RetiredElements) -> None:
        """Drop queued and held interactions for removed elements -- both queues."""
        self._queue, evicted = self._pending.drain_elements(self._queue, retired)
        self._scenes.compensate(evicted)

    def apply_delivery(self, report: DeliveryReport) -> None:
        """Reconcile the interactions we offered with the connection's outcomes."""
        evicted = self._delivery.apply_outcomes(
            self._pending, report.outcomes, time.monotonic()
        )
        self._scenes.compensate(evicted)

    def flush(self) -> None:
        """Offer queued interactions to the connection thread; hold the rest."""
        if not self._queue and self._pending.is_empty:
            return
        for event in self.inputs():
            self._record_event(event.to_log_entry())
        now = time.monotonic()
        self._pending.admit(self._queue, now)
        self._queue.clear()
        expired = self._pending.expire(now)
        self._delivery.offer_due(self._pending, now)
        self._scenes.compensate(expired)
