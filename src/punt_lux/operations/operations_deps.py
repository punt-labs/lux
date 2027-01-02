"""OperationsDeps — the collaborators every concern is built from."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, final

from punt_lux.operations.callbacks import CallbackOperations
from punt_lux.operations.client_listing import ClientListing
from punt_lux.operations.concerns import OperationsConcerns
from punt_lux.operations.config import DisplayModeOperations
from punt_lux.operations.display_control import DisplayControlOperations
from punt_lux.operations.display_link import DisplayLinkOperations
from punt_lux.operations.frame_ender import FrameEnder
from punt_lux.operations.frame_removal import FrameRemover
from punt_lux.operations.identity import IdentityOperations
from punt_lux.operations.launchers import LauncherOperations
from punt_lux.operations.menu_arming_deps import MenuArmingDeps
from punt_lux.operations.menus import (
    CallbackMenuSource,
    MenuDepartureSink,
    MenuOperations,
    MenuOperationsDeps,
)
from punt_lux.operations.pubsub import PubSubOperations
from punt_lux.operations.queries import QueryOperations
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.operations.services import ServiceOperations

if TYPE_CHECKING:
    from punt_lux.hub.callback_hold import CallbackRouter
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.hub import Hub
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.menu_registry import HubMenuRegistry
    from punt_lux.operations.display_link import ReplicatorLink
    from punt_lux.operations.ports import HubPorts
    from punt_lux.operations.room_requests import RoomAccess

__all__ = ["OperationsDeps"]


@final
@dataclass(frozen=True, slots=True)
class OperationsDeps:
    """The Hub's collaborators, and the concerns they make."""

    display: HubDisplay
    replicator: ReplicatorLink
    lifecycle: ClientLifecycle
    clients: HubClientRegistry
    hub: Hub
    menu_registry: HubMenuRegistry
    callback_router: CallbackRouter
    callback_menus: CallbackMenuSource
    ports: HubPorts
    rooms: RoomAccess | Literal["pre_cutover"]

    def concerns(self) -> OperationsConcerns:
        """Wire every concern from injected collaborators, with no singletons."""
        rooms = None if self.rooms == "pre_cutover" else self.rooms
        if self.rooms != "pre_cutover":
            if self.rooms.store is not self.display:
                raise ValueError("Room access must use the Hub's own store")
            self.hub.restrict(self.rooms)
            self.callback_router.restrict()
        self.lifecycle.present_as(
            self.replicator, MenuDepartureSink(self.menu_registry, self.replicator)
        )
        deps = SceneOperationsDeps(
            self.display, self.replicator, self.ports.element_factory, self.hub
        )
        scenes = SceneOperations(deps, rooms)
        callbacks = CallbackOperations(
            self.lifecycle, self.callback_router, self.replicator, rooms
        )
        arming = MenuArmingDeps(
            self.lifecycle, self.clients, self.ports.ensure_writer
        ).arming()
        listing = ClientListing(
            self.display, self.clients, self.hub, self.ports.inbox_depth
        )
        queries = QueryOperations(
            self.ports.frame_reader(self.display, rooms),
            self.ports.display_port,
            listing,
        )
        services = ServiceOperations(self.lifecycle, self.clients, rooms)
        return OperationsConcerns(
            board=self.ports.board(),
            rooms=rooms,
            scenes=scenes,
            pubsub=PubSubOperations(self.hub, self.lifecycle, self.ports, rooms),
            config=DisplayModeOperations(),
            display=DisplayControlOperations(self.ports.display_port, rooms),
            queries=queries,
            menus=MenuOperations(
                MenuOperationsDeps(
                    registry=self.menu_registry,
                    replicator=self.replicator,
                    callback_menus=self.callback_menus,
                    arming=arming,
                    write_lock=self.display.write_lock,
                )
            ),
            identity=IdentityOperations(self.lifecycle, self.clients),
            callbacks=callbacks,
            frame_remover=FrameRemover(self.display, self.replicator),
            frame_ender=FrameEnder(self.display.frames, self.replicator, self.clients),
            link=DisplayLinkOperations(
                self.ports.display_port, self.display, self.replicator
            ),
            services=services,
            launchers=LauncherOperations(services),
        )
