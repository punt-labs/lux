"""The ImGui render loop: paints, and installs what connections hand it.

Never touches a socket: each frame it drains the handoff's inbox and applies every
arrival. Pillow imports at module level; ImGui and OpenGL imports are deferred to
method bodies, so unit tests can import this without a GPU (``run()`` needs one).
"""

from __future__ import annotations

import functools
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from punt_lux.display.arrival_applier import ArrivalApplier
from punt_lux.display.auto_click import AutoClicker
from punt_lux.display.client_queries import ClientQueries
from punt_lux.display.content_fits import ContentFits
from punt_lux.display.frame_body import FrameBody
from punt_lux.display.frame_intake import FrameIntake
from punt_lux.display.frame_painter import FramePainter
from punt_lux.display.frame_smoothness import FrameSmoothness
from punt_lux.display.frame_turn import FrameTurn
from punt_lux.display.handoff import Handoff
from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.display.interaction_outbox import InteractionOutbox
from punt_lux.display.menus.frame_info_button import FrameInfoButton
from punt_lux.display.no_lifecycle import NoLifecycle
from punt_lux.display.pending_interactions import PendingInteractions
from punt_lux.display.query_dispatcher import QueryRouter
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.replica import Frame, PopupLedger, SceneReplica
from punt_lux.display.replica.menu_replica import MenuReplica, OwnMenus
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.terminal.activity import TerminalActivity
from punt_lux.display.texture_cache import TextureCache
from punt_lux.display.tiled_frames import TiledFrames
from punt_lux.display.window_chrome import WindowChrome
from punt_lux.display.window_settings import WindowSettings
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model import SceneMessage

if TYPE_CHECKING:
    from punt_lux.display.connection.arrivals import SceneArrived
    from punt_lux.display.keys.display_keys import DisplayKeys
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.settings import RememberedChrome, SettingsStore
    from punt_lux.display.window_lifecycle import WindowLifecycle
    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)


class RenderLoop:
    """The ImGui render loop, fed by the connection thread through a handoff."""

    _socket_path: Path
    _intake: FrameIntake
    _scenes: SceneReplica
    _addressing: AddressRendering
    _outbox: InteractionOutbox
    _textures: TextureCache
    _menus: MenuReplica
    _frame_info_button: FrameInfoButton
    _content_fits: ContentFits
    _tiles: TiledFrames
    _keys: DisplayKeys
    _body: FrameBody
    _painter: FramePainter
    _settings: WindowSettings
    _saved: SettingsStore
    _chrome: RememberedChrome
    _test_auto_click: bool
    _query_router: QueryRouter
    _queries: ClientQueries
    _imgui_renderer_factory: ImGuiRendererFactory
    _setup: DisplaySetup
    _luxd_factory: Any  # JsonElementFactory, declared Any to avoid an import cycle
    _turn: FrameTurn
    _smoothness: FrameSmoothness

    def __new__(
        cls,
        socket_path: str | None = None,
        *,
        test_auto_click: bool = False,
        handoff: Handoff | None = None,  # PY-TS-14 OK: None builds a detached one
        lifecycle: WindowLifecycle | None = None,  # PY-TS-14 OK: None owns no process
        pending: PendingInteractions | None = None,  # PY-TS-14 OK: None is the default
    ) -> Self:
        self = super().__new__(cls)
        self._socket_path = DisplayPaths(
            Path(socket_path) if socket_path else None
        ).socket_path
        handoff = Handoff.detached() if handoff is None else handoff
        lifecycle = NoLifecycle() if lifecycle is None else lifecycle
        popups = PopupLedger()
        self._scenes = SceneReplica(
            popups=popups,
            on_scene_replaced=lambda retired: self._outbox.drain_elements(retired),
            on_terminals_held=TerminalActivity.retain,
            on_frame_raised=lambda key: self._tiles.raised(key),
        )
        self._query_router = QueryRouter(
            self._scenes, handoff.log, lambda key: self._tiles.room_of(key)
        )
        terminals = TerminalActivity.install(handoff, self._query_router.record_error)
        delivery = InteractionDelivery(handoff=handoff, scenes=self._scenes)
        pending = PendingInteractions() if pending is None else pending
        self._outbox = InteractionOutbox(
            pending=pending,
            delivery=delivery,
            scenes=self._scenes,
            record_event=self._query_router.record_event,
        )
        self._body = FrameBody(self._scenes, self._render_framed_scene)
        # Inline import keeps this off efferent coupling.
        from punt_lux.display.replica.address_rendering import AddressRendering

        self._addressing = AddressRendering()
        self._saved = DisplaySetup.settings_store()
        self._chrome = DisplaySetup.chrome(WindowChrome(), self._saved)
        self._settings = WindowSettings(
            lambda theme: terminals.wear(theme.name), self._saved
        )
        self._smoothness = FrameSmoothness.standard()
        self._content_fits = ContentFits()
        self._tiles = TiledFrames(
            self._scenes, self._outbox.emit, self._content_fits, self._settings.tiling
        )
        layout = DisplaySetup.layout(handoff.log.record_error)
        self._keys = DisplaySetup.keys(
            layout, self._settings.toggle_tile_names, self._smoothness
        )
        self._menus = MenuReplica(
            click_room=lambda: self._tiles.current_room_id,
            emit_event=self._outbox.emit,
            on_raise_frame=self._tiles.raise_frame,
            own=OwnMenus(
                settings=self._settings,
                get_all_frames=self._scenes.all_frames,
                addressing=self._addressing,
                on_tile_all=self._tiles.tile_all,
                can_tile_all=lambda: self._tiles.can_tile_all,
                rooms=self._tiles,
                is_tiling=lambda: self._tiles.is_tiling,
                on_toggle_tiling=self._tiles.toggle_tiling,
                on_raise_frame=self._tiles.raise_frame,
                on_open_keys=self._keys.open_panel,
                on_open_performance=self._smoothness.open_window,
                chrome=self._chrome,
            ),
            hub_chords=layout.hub_chords(),
        )
        self._keys.bind(self._tiles, self._menus)
        self._frame_info_button = FrameInfoButton(
            frame_for=self._scenes.frame, facts_for=self._scenes.owner_facts_for
        )
        self._query_router.register_handler("list_menus", self._menus.inventory_report)
        # Inline import keeps this off efferent coupling.
        from punt_lux.display.json_decode_sentinel import JsonDecodeSentinel

        self._luxd_factory = JsonDecodeSentinel.install()
        self._textures = TextureCache(self._query_router.record_error)
        self._test_auto_click = test_auto_click
        self._setup = DisplaySetup(self._query_router.record_error)
        self._imgui_renderer_factory = ImGuiRendererFactory(
            widget_state=self._scenes.blank_widget_state(),  # swapped per scene
            popups=popups,
            texture_cache=self._textures,
            # Display-tier emit is a no-op; interactions route to the Hub.
            emit=lambda _msg: None,
            markdown_host=self._setup.markdown_host,
            split_positions=DisplaySetup.split_positions(self._saved),
        )

        # Register display-specific query handlers that need ImGui state.
        self._queries = ClientQueries(
            handoff=handoff,
            query_router=self._query_router,
            scenes=self._scenes,
            geometry=self._imgui_renderer_factory.geometry.recorder,
            settings=self._settings,
        )
        self._painter = FramePainter(
            addressing=self._addressing,
            tiles=self._tiles,
            body=self._body,
            info=self._frame_info_button,
            geometry=self._imgui_renderer_factory.geometry,
        )
        self._turn = FrameTurn.standard(
            queries=self._queries,
            router=self._query_router,
            meter=self._smoothness.meter,
        )
        arrivals = ArrivalApplier(
            scenes=self._scenes,
            menus=self._menus,
            settings=self._settings,
            addressing=self._addressing,
            queries=self._queries,
            delivery=delivery,
            pending=pending,
            lifecycle=lifecycle,
            install=self._install_scene,
            record_error=self._query_router.record_error,
        )
        self._intake = FrameIntake(
            handoff=handoff,
            arrivals=arrivals,
            terminals=terminals,
            lifecycle=lifecycle,
        )
        return self

    @property
    def socket_path(self) -> Path:
        return self._socket_path

    @property
    def query_router(self) -> QueryRouter:
        """Return the query dispatcher for external handler registration."""
        return self._query_router

    @property
    def scenes(self) -> SceneReplica:
        """Return the scene replica for external inspection."""
        return self._scenes

    # -- public entry point ------------------------------------------------

    def run(self) -> None:
        """Open the window and paint until it closes (blocking -- ImGui owns the loop).

        The process that owns the connection thread has already claimed the socket
        and started serving before this is called.
        """
        from imgui_bundle import immapp

        record_error = self._query_router.record_error
        DisplaySetup.keep_settings(self._saved, record_error)
        self._tiles.keep(record_error)
        runner_params = DisplaySetup.parameters()
        self._chrome.configure(runner_params)
        self._settings.fonts.configure(runner_params, record_error)
        runner_params.callbacks.post_init = self._on_post_init
        runner_params.callbacks.setup_imgui_style = self._settings.restyle
        runner_params.callbacks.show_gui = functools.partial(
            self._turn.run,
            self._intake.begin_frame,
            TerminalActivity.pump,
            self._render_scene,
            self._outbox.flush,
            self._saved.retry_if_due,
        )
        runner_params.callbacks.before_swap = self._turn.before_swap
        runner_params.callbacks.after_swap = self._turn.after_swap
        runner_params.callbacks.before_exit = self._on_exit

        addons = self._setup.addons()
        immapp.run(runner_params, addons)

    # -- ImGui callbacks ---------------------------------------------------

    def _on_post_init(self) -> None:
        """Initialize graphics resources once the OpenGL context is ready."""
        DisplaySetup.post_init()
        self._settings.start()
        self._intake.window_opened()

    def _on_exit(self) -> None:
        """Release graphics resources before the window closes."""
        TerminalActivity.close()
        self._saved.save_owed()
        self._tiles.save()
        self._textures.cleanup()
        self._intake.window_closing()
        logger.info("Display server stopped")

    def _install_scene(self, arrival: SceneArrived) -> None:
        """Route a scene into its frame, creating the frame if needed."""
        msg = arrival.scene
        self._turn.scene_received(msg.id)
        self._wrap_abc_elements(msg)
        self._scenes.handle_framed_scene(msg, arrival.generation.value, arrival.hub)
        if self._test_auto_click:
            self._auto_click_buttons(msg, arrival.hub)

    def _wrap_abc_elements(self, msg: SceneMessage) -> None:
        """Install a received scene's elements: factory, remote handlers, plot audit.

        The Display's ``ImGuiRendererFactory`` does the work once per arrival.
        """
        self._imgui_renderer_factory.receive(msg, self._outbox.emit)

    def _auto_click_buttons(self, msg: SceneMessage, hub: HubId) -> None:
        """Enqueue synthetic interactions for testable elements (test mode).

        They run before the first paint names a scene, so each is stamped with the
        arriving scene here or the Hub could not resolve which scene it belongs to.
        """
        with self._outbox.stamping_as(self._scenes.scene_key(hub, msg.id)):
            AutoClicker(self._outbox.emit).click_all(msg)

    # -- rendering ---------------------------------------------------------

    def _render_scene(self) -> None:
        from imgui_bundle import imgui

        self._settings.hold_sizes(imgui.get_style())

        self._menus.render_bar(imgui)
        DisplaySetup.background(imgui)
        self._imgui_renderer_factory.popups.begin_frame()
        self._keys.run()

        # A click on the background opens the World menu; a tile's name is not it.
        if not self._tiles.is_over_name(imgui):
            self._menus.check_world_menu_background_click(imgui)

        # Every scene renders inside a frame (workspace model); there is no
        # unframed scene surface — the Hub frames every scene at the boundary.
        self._render_frames(imgui)

        # Display-owned windows float above the frames: they are drawn after them.
        self._menus.render_world_panel(imgui)
        self._keys.render_panel(imgui)

        # Info popup in ImGui's popup layer, above its frame: after the frames, so
        # a glyph press sees it still open on the frame ImGui shuts it.
        self._frame_info_button.render_popup(imgui)

        # Promote this frame's rects into the snapshot the next frame's query
        # reads (that query runs in poll_clients before the next render).
        self._imgui_renderer_factory.geometry.complete()

    def _render_frames(self, imgui: Any) -> None:
        """Render each frame as an ImGui inner window, placed by the tile layout."""
        sm = self._scenes
        frames = sm.on_screen_frames()
        placement = self._tiles.begin_pass(
            frames,
            imgui,
            shows_names=self._settings.tile_names_shown,
            theme=self._settings.theme,
            panel_held=self._keys.panel_has_focus,
        )

        minimized_frames: list[str] = []
        for frame in placement.frames:
            result, hovered = self._painter.paint(frame, imgui, placement)
            if hovered:
                self._tiles.select_under_pointer(frame, imgui)
            if result == "minimized":
                minimized_frames.append(frame.frame_id)
            elif result == "ended":
                sm.departure.of_close(frame, self._outbox.emit)
        placement.raise_floats(
            imgui, placement.frames, self._addressing.frame_window_label
        )
        for fid in minimized_frames:
            sm.minimize(fid)
        self._tiles.paint_over(imgui, self._addressing, placement)

    def _render_framed_scene(self, frame: Frame, scene_id: str) -> None:
        """Render a scene's elements inside a frame."""
        ws = self._scenes.widget_state_for(scene_id, frame.hub)
        self._imgui_renderer_factory.enter_scene(frame.hub, scene_id, ws)
        TerminalActivity.painting(frame.hub)
        # The outbox stamps the Hub and scene onto any interaction naming neither;
        # without naming this scene, clicks would carry a prior frame's.
        self._outbox.painting(self._scenes.scene_key(frame.hub, scene_id))
        self._turn.scene_painted(scene_id)
        scene = frame.scenes[scene_id]
        # Every kind is an Element-ABC subclass, so painting is one render() call.
        try:
            for elem in scene.elements:
                elem.render()
        finally:
            self._imgui_renderer_factory.popups.leave_scene()
