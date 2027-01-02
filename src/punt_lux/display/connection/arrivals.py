"""The values the connection thread hands the render thread, as a closed union."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.display.connection.delivery_report import DeliveryReport
from punt_lux.display.connection.link_arrivals import (
    HubTerminalArrival,
)

if TYPE_CHECKING:
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.wire.model import (
        CallbackMenuMessage,
        IntrospectRequest,
        ListScenesRequest,
        MenuMessage,
        QueryRequest,
        SceneMessage,
        ThemeMessage,
    )
    from punt_lux.wire.model.identity import HubId

__all__ = [
    "Arrival",
    "CallbackMenusArrived",
    "ClientDeparted",
    "ClientIdentified",
    "ConnectionsFailed",
    "ManifestArrived",
    "MenusArrived",
    "QueryAsked",
    "SceneArrived",
    "ThemeArrived",
]


@final
@dataclass(frozen=True, slots=True)
class SceneArrived:
    """A scene from an identified Hub, decoded; ``arrived_at`` is monotonic."""

    generation: ClientGeneration
    hub: HubId
    scene: SceneMessage
    arrived_at: float


@final
@dataclass(frozen=True, slots=True)
class MenusArrived:
    """A Hub's agent-menu tree."""

    hub: HubId
    menus: MenuMessage


@final
@dataclass(frozen=True, slots=True)
class CallbackMenusArrived:
    """A Hub's callback-menu tree."""

    hub: HubId
    menus: CallbackMenuMessage
    generation: ClientGeneration


@final
@dataclass(frozen=True, slots=True)
class ThemeArrived:
    """A Hub's theme selection."""

    hub: HubId
    theme: ThemeMessage


@final
@dataclass(frozen=True, slots=True)
class ManifestArrived:
    """A Hub's complete set of live scene ids.

    ``live_hubs`` is read on the connection thread when the manifest is read, so
    everything the thread posted earlier is earlier in the inbox.
    """

    hub: HubId
    scene_ids: frozenset[str]
    live_hubs: frozenset[HubId]


@final
@dataclass(frozen=True, slots=True)
class ClientIdentified:
    """A peer passed the identity gates as ``hub``, declaring its instance ID."""

    generation: ClientGeneration
    hub: HubId
    hub_instance_id: str = ""
    transport: str = ""


@final
@dataclass(frozen=True, slots=True)
class ClientDeparted:
    """A client's connection ended; ``hub`` is read before the registry forgets it."""

    generation: ClientGeneration
    hub: HubId | None  # None: the client left before it identified
    live_hubs: frozenset[HubId] = frozenset()  # the Hubs still connected


@final
@dataclass(frozen=True, slots=True)
class QueryAsked:
    """A question only the render thread can answer, from ``generation``."""

    generation: ClientGeneration
    request: IntrospectRequest | ListScenesRequest | QueryRequest


@final
@dataclass(frozen=True, slots=True)
class ConnectionsFailed:
    """The connection loop ended on an unexpected exception: the Display must end."""

    error: Exception


type Arrival = (
    SceneArrived
    | MenusArrived
    | CallbackMenusArrived
    | ThemeArrived
    | ManifestArrived
    | ClientIdentified
    | ClientDeparted
    | QueryAsked
    | DeliveryReport
    | ConnectionsFailed
    | HubTerminalArrival
)
