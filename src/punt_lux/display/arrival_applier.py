"""ArrivalApplier -- installs what the connection thread handed the render thread."""

from __future__ import annotations

import logging
import time
from functools import singledispatchmethod
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.arrivals import (
    CallbackMenusArrived,
    ClientDeparted,
    ClientIdentified,
    ConnectionsFailed,
    ManifestArrived,
    MenusArrived,
    QueryAsked,
    SceneArrived,
    ThemeArrived,
)
from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.delivery_report import DeliveryReport
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.client_queries import ClientQueries
    from punt_lux.display.connection.arrivals import Arrival
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.interaction_delivery import InteractionDelivery
    from punt_lux.display.pending_interactions import PendingInteractions
    from punt_lux.display.replica import SceneReplica
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.replica.menu_replica import MenuReplica
    from punt_lux.display.window_lifecycle import WindowLifecycle
    from punt_lux.display.window_settings import WindowSettings

logger = logging.getLogger(__name__)

__all__ = ["ArrivalApplier"]


@final
class ArrivalApplier:
    """Applies one arrival to the replica, the menus, the queries or the process.

    The connection thread has already checked identity, so every content arrival
    names its Hub. An install that raises is caught at this boundary: no agent
    input may end the Display (DES-043), and the Hub is told nothing, since what the
    Display does with a message it accepted is the Display's business. The failure
    goes to the log ``error_ls`` reads.
    """

    _scenes: SceneReplica
    _menus: MenuReplica
    _settings: WindowSettings
    _addressing: AddressRendering
    _queries: ClientQueries
    _delivery: InteractionDelivery
    _pending: PendingInteractions
    _lifecycle: WindowLifecycle
    _install: Callable[[SceneArrived], None]
    _record_error: ErrorRecorder
    __slots__ = (
        "_addressing",
        "_delivery",
        "_install",
        "_lifecycle",
        "_menus",
        "_pending",
        "_queries",
        "_record_error",
        "_scenes",
        "_settings",
    )

    def __new__(
        cls,
        *,
        scenes: SceneReplica,
        menus: MenuReplica,
        settings: WindowSettings,
        addressing: AddressRendering,
        queries: ClientQueries,
        delivery: InteractionDelivery,
        pending: PendingInteractions,
        lifecycle: WindowLifecycle,
        install: Callable[[SceneArrived], None],
        record_error: ErrorRecorder,
    ) -> Self:
        self = super().__new__(cls)
        self._scenes = scenes
        self._menus = menus
        self._settings = settings
        self._addressing = addressing
        self._queries = queries
        self._delivery = delivery
        self._pending = pending
        self._lifecycle = lifecycle
        self._install = install
        self._record_error = record_error
        return self

    @singledispatchmethod
    def apply(self, arrival: Arrival) -> None:
        """Apply ``arrival``; the kinds are the closed ``Arrival`` union."""
        msg = f"no applier for {type(arrival).__name__}"
        raise ProgrammerError(msg)

    @apply.register
    def _scene(self, arrival: SceneArrived) -> None:
        try:
            self._install(arrival)
        except ProgrammerError:
            raise
        except Exception as exc:  # install boundary: no agent input ends the Display
            logger.exception("installing scene %s failed", arrival.scene.id)
            self._record_error("error", str(exc), f"scene:{arrival.scene.id}")

    @apply.register
    def _menus_arrived(self, arrival: MenusArrived) -> None:
        self._menus.replace_agent_menus(arrival.menus.menus, arrival.hub)

    @apply.register
    def _callback_menus(self, arrival: CallbackMenusArrived) -> None:
        self._menus.replace_callback_menus(arrival.menus.submenus, arrival.hub)

    @apply.register
    def _theme(self, arrival: ThemeArrived) -> None:
        self._settings.apply_theme(arrival.theme.theme)

    @apply.register
    def _manifest(self, arrival: ManifestArrived) -> None:
        self._scenes.departure.sweep.run(
            arrival.hub, arrival.scene_ids, arrival.live_hubs
        )

    @apply.register
    def _identified(self, arrival: ClientIdentified) -> None:
        self._addressing.note_connection(arrival.hub, str(arrival.generation))
        self._scenes.departure.sweep.instances.note(
            arrival.hub, arrival.hub_instance_id
        )

    @apply.register
    def _departed(self, arrival: ClientDeparted) -> None:
        self._scenes.reassign_scenes_of(
            arrival.generation.value, ClientGeneration.orphan().value
        )
        if arrival.hub is None:
            return
        self._menus.forget_hub(arrival.hub)
        self._addressing.forget_connection(arrival.hub, str(arrival.generation))
        if arrival.hub not in arrival.live_hubs:
            self._scenes.departure.sweep.depart(arrival.hub)

    @apply.register
    def _asked(self, arrival: QueryAsked) -> None:
        self._queries.answer(arrival.request, arrival.generation)

    @apply.register
    def _delivered(self, arrival: DeliveryReport) -> None:
        evicted = self._delivery.apply_outcomes(
            self._pending, arrival.outcomes, time.monotonic()
        )
        self._scenes.compensate(evicted)

    @apply.register
    def _failed(self, arrival: ConnectionsFailed) -> None:
        self._lifecycle.connections_failed(arrival.error)
