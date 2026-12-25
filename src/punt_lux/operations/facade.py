"""The Operations facade — one object exposing every capability.

Composes the concern classes so a single caller — MCP, REST, or a test — has
one object to call, every collaborator injected into ``for_store``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.operations.callbacks import CallbackOperations
from punt_lux.operations.client_listing import ClientListing
from punt_lux.operations.concerns import OperationsConcerns
from punt_lux.operations.config import DisplayModeOperations
from punt_lux.operations.conveniences import ConvenienceOperations
from punt_lux.operations.display_control import DisplayControlOperations
from punt_lux.operations.display_link import DisplayLinkOperations
from punt_lux.operations.frame_ender import FrameEnder
from punt_lux.operations.frame_removal import FrameRemover
from punt_lux.operations.identity import IdentityOperations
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
from punt_lux.operations.timing import Timed
from punt_lux.wire.operations.inspect_scope import HUB_ONLY, InspectScope
from punt_lux.wire.operations.recv_wait import RecvWait

if TYPE_CHECKING:
    from punt_lux.hub.callback_hold import CallbackRouter
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.hub import Hub
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.menu_registry import HubMenuRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.display_link import ReplicatorLink
    from punt_lux.operations.ports import HubPorts
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.model.session_callback import CallbackInvocation
    from punt_lux.wire.operations import (
        Cleared,
        DisplayModeState,
        OpError,
        Published,
        PublishRequest,
        Received,
        RenderRequest,
        RenderTableRequest,
        SceneShown,
        Subscribed,
        Unsubscribed,
        UpdateRequest,
    )
    from punt_lux.wire.operations.callbacks import (
        RegisterCallbackRequest,
        UnregisterCallbackRequest,
    )
    from punt_lux.wire.operations.display_frames import FrameStates
    from punt_lux.wire.operations.display_info import DisplayInfo
    from punt_lux.wire.operations.display_link import DisplayLinkState
    from punt_lux.wire.operations.display_perf import DisplayPerf
    from punt_lux.wire.operations.display_probe import Pong, Screenshot
    from punt_lux.wire.operations.display_state import DisplayStateSnapshot
    from punt_lux.wire.operations.frame_end import FrameEndResult
    from punt_lux.wire.operations.identity import Identified
    from punt_lux.wire.operations.menu_results import MenuList, Ok, SetMenuRequest
    from punt_lux.wire.operations.query_clients import ClientList
    from punt_lux.wire.operations.query_errors import RecentErrors
    from punt_lux.wire.operations.query_events import RecentEvents
    from punt_lux.wire.operations.query_inspection import SceneInspection
    from punt_lux.wire.operations.query_scenes import SceneList
    from punt_lux.wire.operations.service_requests import (
        RegisterServiceRequest,
        RelayRequest,
    )
    from punt_lux.wire.operations.service_results import RelayReply, ServiceList
    from punt_lux.wire.operations.theme import ThemeState
    from punt_lux.wire.operations.window import WindowSettings

__all__ = ["Operations"]


@final
class Operations:
    """A single object exposing every capability, composed from concern classes."""

    _scenes: SceneOperations
    _conveniences: ConvenienceOperations
    _pubsub: PubSubOperations
    _config: DisplayModeOperations
    _display: DisplayControlOperations
    _queries: QueryOperations
    _menus: MenuOperations
    _identity: IdentityOperations
    _callbacks: CallbackOperations
    _frame_remover: FrameRemover
    _frame_ender: FrameEnder
    _link: DisplayLinkOperations
    _services: ServiceOperations
    __slots__ = (
        "_callbacks",
        "_config",
        "_conveniences",
        "_display",
        "_frame_ender",
        "_frame_remover",
        "_identity",
        "_link",
        "_menus",
        "_pubsub",
        "_queries",
        "_scenes",
        "_services",
    )

    def __new__(cls, concerns: OperationsConcerns) -> Self:
        self = super().__new__(cls)
        self._scenes = concerns.scenes
        self._conveniences = ConvenienceOperations(concerns.scenes)
        self._pubsub = concerns.pubsub
        self._config = concerns.config
        self._display = concerns.display
        self._queries = concerns.queries
        self._menus = concerns.menus
        self._identity = concerns.identity
        self._callbacks = concerns.callbacks
        self._frame_remover = concerns.frame_remover
        self._frame_ender = concerns.frame_ender
        self._link = concerns.link
        self._services = concerns.services
        return self

    @classmethod
    def for_store(
        cls,
        display: HubDisplay,
        replicator: ReplicatorLink,
        *,
        lifecycle: ClientLifecycle,
        clients: HubClientRegistry,
        hub: Hub,
        menu_registry: HubMenuRegistry,
        callback_router: CallbackRouter,
        callback_menus: CallbackMenuSource,
        ports: HubPorts,
    ) -> Self:
        """Wire every concern class from injected collaborators — no singletons."""
        lifecycle.present_as(replicator, MenuDepartureSink(menu_registry, replicator))
        deps = SceneOperationsDeps(display, replicator, ports.element_factory, hub)
        scenes = SceneOperations(deps)
        callbacks = CallbackOperations(lifecycle, callback_router, replicator)
        arming = MenuArmingDeps(lifecycle, clients, ports.ensure_writer).arming()
        listing = ClientListing(display, clients, hub, ports.inbox_depth)
        queries = QueryOperations(display, ports.display_port, listing)
        return cls(
            OperationsConcerns(
                scenes=scenes,
                pubsub=PubSubOperations(hub, lifecycle, ports),
                config=DisplayModeOperations(),
                display=DisplayControlOperations(ports.display_port),
                queries=queries,
                menus=MenuOperations(
                    MenuOperationsDeps(
                        registry=menu_registry,
                        replicator=replicator,
                        callback_menus=callback_menus,
                        arming=arming,
                        write_lock=display.write_lock,
                    )
                ),
                identity=IdentityOperations(lifecycle, clients),
                callbacks=callbacks,
                frame_remover=FrameRemover(display, replicator),
                frame_ender=FrameEnder(display.frames, replicator, clients),
                link=DisplayLinkOperations(ports.display_port, display, replicator),
                services=ServiceOperations(lifecycle, clients),
            )
        )

    @Timed("render")
    def render(
        self, request: RenderRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Install a whole scene."""
        return self._scenes.render(request, scope=scope)

    @Timed("update")
    def update(
        self, scene_id: str, request: UpdateRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Apply a patch batch to a scene."""
        return self._scenes.update(scene_id, request, scope=scope)

    @Timed("clear")
    def clear(self, *, scope: Scope) -> Cleared | OpError:
        """Clear every scene the caller owns."""
        return self._scenes.clear(scope=scope)

    @Timed("clear_scene")
    def clear_scene(self, *, scope: Scope, scene_id: str) -> Cleared | OpError:
        """Clear just ``scene_id``; unknown or unowned is an error, not a false pass."""
        return self._scenes.clear(scope=scope, scene_id=scene_id)

    @Timed("render_table")
    def render_table(
        self, request: RenderTableRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Render a filterable table scene."""
        return self._conveniences.render_table(request, scope=scope)

    def subscribe(self, topic: str, *, scope: Scope) -> Subscribed | OpError:
        """Subscribe the caller's session to a topic (reserved topics refused)."""
        return self._pubsub.subscribe(topic, scope=scope)

    def unsubscribe(self, topic: str, *, scope: Scope) -> Unsubscribed | OpError:
        """Unsubscribe the caller's session from a topic (reserved topics refused)."""
        return self._pubsub.unsubscribe(topic, scope=scope)

    def publish(
        self, topic: str, request: PublishRequest, *, scope: Scope
    ) -> Published | OpError:
        """Publish a payload to a topic's subscribers (reserved topics refused)."""
        return self._pubsub.publish(topic, request, scope=scope)

    async def receive(self, *, scope: Scope, wait: RecvWait) -> Received | OpError:
        """Take the next business event, waiting up to ``wait`` for one."""
        return await self._pubsub.receive(scope=scope, wait=wait)

    def read_display_mode(self, repo: str) -> DisplayModeState | OpError:
        """Read a project's display mode."""
        return self._config.read_display_mode(repo)

    def get_display_info(self) -> DisplayInfo | OpError:
        """Return the display's backend, geometry, frame rate, and identity."""
        return self._display.get_display_info()

    def get_theme(self) -> ThemeState | OpError:
        """Return the active theme and the themes available to switch to."""
        return self._display.get_theme()

    def get_window_settings(self) -> WindowSettings | OpError:
        """Return the window's opacity, font scale, decoration, and idle rate."""
        return self._display.get_window_settings()

    def screenshot(self) -> Screenshot | OpError:
        """Capture the display framebuffer and return the image path."""
        return self._display.screenshot()

    def ping(self, wait: float | None = None) -> Pong | OpError:
        """Round-trip a ping bounded by ``wait`` seconds (``None`` uses the budget)."""
        return self._display.ping(wait)

    @Timed("frame_ls")
    def list_frames(self) -> FrameStates | OpError:
        """List every frame the display holds and where it is showing each one."""
        return self._display.list_frames()

    @Timed("remove_frame")
    def remove_frame(self, frame_id: str, *, scope: Scope) -> Ok | OpError:
        """Remove the caller's own frame's content; ``frame_remove`` calls this."""
        return self._frame_remover.remove(frame_id, scope.connection_id)

    @Timed("end_frame")
    def end_frame(self, frame_id: str, *, scope: Scope) -> FrameEndResult | OpError:
        """Run a frame's declared end action; ``frame_end`` calls this."""
        return self._frame_ender.end(frame_id, scope.connection_id)

    @Timed("show_outcome")
    def show_outcome(
        self, nonce: str, number: int, *, scope: Scope
    ) -> dict[str, object]:
        """Return what became of the caller's show request, finally, as JSON."""
        return self._frame_ender.show_outcome(nonce, number, scope.connection_id)

    def inspect_scene(
        self, scene_id: str, *, scope: Scope, facts: InspectScope = HUB_ONLY
    ) -> SceneInspection | OpError:
        """Return the caller's own scene tree; ``facts`` adds proxied geometry."""
        return self._queries.inspect_scene(scene_id, scope, facts)

    def list_scenes(self, facts: InspectScope = HUB_ONLY) -> SceneList:
        """List every live scene and frame; ``facts`` adds proxied visibility."""
        return self._queries.list_scenes(facts)

    def list_clients(self) -> ClientList:
        """List the Hub's sessions and their scopes."""
        return self._queries.list_clients()

    def list_recent_events(self, count: int) -> RecentEvents | OpError:
        """Return the display's recent interactions, proxied."""
        return self._queries.list_recent_events(count)

    def list_errors(self, count: int) -> RecentErrors | OpError:
        """Return the display's recent errors, proxied."""
        return self._queries.list_errors(count)

    def get_display_perf(self) -> DisplayPerf | OpError:
        """Return the display's frame-smoothness readout, proxied."""
        return self._display.get_display_perf()

    def get_display_state(self, *, scope: Scope) -> DisplayStateSnapshot | OpError:
        """Return the caller's own widget/frame state, proxied."""
        return self._queries.display_state(scope)

    @Timed("set_menu")
    def set_menu(
        self, request: SetMenuRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Replace the caller's Hub-owned menu bar; the replicator pushes it."""
        return self._menus.set_menu(request, scope=scope)

    def list_menus(self) -> MenuList:
        """Return the Hub-authoritative menu bar, including the callback submenus."""
        return self._menus.list_menus()

    @Timed("register_callback")
    def register_callback(
        self, request: RegisterCallbackRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Register a menu callback for the caller's session; the replicator pushes."""
        return self._callbacks.register_callback(request, scope=scope)

    @Timed("unregister_callback")
    def unregister_callback(
        self, request: UnregisterCallbackRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Withdraw one of the caller's menu callbacks; the replicator pushes."""
        return self._callbacks.unregister_callback(request, scope=scope)

    def pending_callbacks(self, *, scope: Scope) -> tuple[CallbackInvocation, ...]:
        """Return the caller's held callback invocations without clearing them."""
        return self._callbacks.pending_callbacks(scope=scope)

    def register_service(
        self, request: RegisterServiceRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Register the service the caller serves."""
        return self._services.register_service(request, scope=scope)

    def list_services(self, *, scope: Scope) -> ServiceList:
        """List which hosts serve which services."""
        return self._services.list_services(scope=scope)

    def relay(
        self, request: RelayRequest | OpError, *, scope: Scope
    ) -> RelayReply | OpError:
        """Relay a typed request to the client that serves its service."""
        return self._services.relay(request, scope=scope)

    def identify(
        self, declaration: dict[str, object], *, scope: Scope
    ) -> Identified | OpError:
        """Record the caller's declared identity, or reject a malformed one."""
        return self._identity.identify(declaration, scope=scope)

    def identity_of(self, *, scope: Scope) -> ClientIdentity | None:
        """Return the identity already declared for ``scope``, or ``None``."""
        return self._identity.current(scope)

    def drop_session(self, connection_id: ConnectionId) -> None:
        """Drop the departed session's agent menu bar and re-push both families.

        One ``mark_menus`` re-reads the live set at send time, dropping both this
        session's agent bar and its Projects submenu.
        """
        self._menus.drop_session(connection_id)
        self._callbacks.drop_session()

    def get_link(self) -> DisplayLinkState:
        """Return the Hub's observed display-link state; never a fault."""
        return self._link.get_link()
