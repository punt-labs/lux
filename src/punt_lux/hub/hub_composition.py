"""luxd's composition root — the one wiring its surfaces are built from.

luxd serves MCP and REST out of one process over one set of Hub singletons, and
each surface used to wire that set itself: the same ports, the same facade call,
the same Details binding, written twice. Two copies of a wiring recipe drift, and
a surface wired differently from its sibling answers differently.

So the recipe lives here once and each surface asks for what it needs. This is
the only place that reaches the process singletons; nothing under ``operations/``
does, which is what keeps the engine constructible in a test from fakes alone.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from punt_lux.hub import (
    hub,
    hub_clients,
    hub_display,
    hub_lifecycle,
)
from punt_lux.hub.details_instance import hub_client_details
from punt_lux.hub.frame_owner_facts_instance import hub_frame_owner_facts
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.inbox import bind_inbox, ensure_writer, inbox_depth_for
from punt_lux.hub.peripherals import DISPLAY, display_clients, peripherals
from punt_lux.hub.replicator_instance import (
    hub_callback_menus,
    hub_callback_router,
    hub_menu_registry,
    hub_replicator,
)
from punt_lux.hub.room_services import RoomServices
from punt_lux.operations import HubPorts, Operations
from punt_lux.operations.canonical_frame_owner import CanonicalFrameOwner
from punt_lux.operations.client_details_port import ClientDetailsPort
from punt_lux.operations.display_connection import HubDisplayConnection
from punt_lux.operations.operations_deps import OperationsDeps
from punt_lux.service.display_paths import DisplayPaths

if TYPE_CHECKING:
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.peer_reads.sharing import FrameSharing

__all__ = ["HubComposition"]

_ROOMS = RoomServices(hub_display)


@final
class HubComposition:
    """Wires luxd's Hub singletons into the collaborators a surface is given."""

    __slots__ = ()

    @staticmethod
    def sharing() -> FrameSharing:
        """Share live frame links across the REST and MCP readers."""
        return _ROOMS.frames

    @classmethod
    def operations(cls) -> Operations:
        """Compose the operations facade every surface calls."""
        ports = cls.ports()
        cls._bind_frame_owner_facts(ports)
        return Operations(
            OperationsDeps(
                hub_display,
                hub_replicator,
                lifecycle=hub_lifecycle,
                clients=hub_clients,
                hub=hub,
                menu_registry=hub_menu_registry,
                callback_router=hub_callback_router,
                callback_menus=hub_callback_menus,
                ports=ports,
                rooms=_ROOMS.access,
            ).concerns()
        )

    @classmethod
    def bind_path_opener(cls) -> None:
        """Bind what opens a path clicked in a terminal; the served app calls it."""
        _ROOMS.bind_paths(cls.operations(), hub_replicator)

    @staticmethod
    def _bind_frame_owner_facts(ports: HubPorts) -> None:
        """Bind the reader the replicator resolves a scene's owner facts through.

        Mirrors :meth:`bind_client_details`: the replicator is built before the
        operations layer exists, so it holds a Null Object from the start; this
        wires the real reader once operations are composed. Idempotent, so
        either composition root -- MCP or REST -- may run it; last wins.
        """
        hub_frame_owner_facts.bind(
            CanonicalFrameOwner.for_store(
                hub_display, hub_clients, hub=hub, ports=ports
            )
        )

    @classmethod
    def bind_client_details(cls) -> None:
        """Bind the Details command the Hub's interaction dispatch runs.

        A click lands in the domain layer, which may not call operations, so the
        process binds the renderer here, built from the store and ports directly.
        """
        hub_client_details.bind(
            ClientDetailsPort.for_store(
                hub_display,
                hub_clients,
                hub_replicator,
                hub=hub,
                ports=cls.ports(),
            )
        )

    @classmethod
    def ports(cls) -> HubPorts:
        """Bundle the Hub collaborators — element decode, inbox, display."""
        return HubPorts(
            board_access=_ROOMS.writers(),
            rooms=hub_display.rooms,
            peer_reads=cls.sharing().reader,
            element_factory=hub_element_factory,
            ensure_writer=ensure_writer,
            bind_inbox=bind_inbox,
            inbox_depth=inbox_depth_for,
            display_port=cls.display_port(),
        )

    @staticmethod
    def display_port() -> DisplayPort:
        """Build luxd's one bounded connection to the display for proxied ops."""
        return HubDisplayConnection(
            is_running=lambda: display_clients.is_remote or DisplayPaths().is_running(),
            clients=peripherals.require(DISPLAY),
        )
