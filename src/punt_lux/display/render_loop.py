"""The ImGui render loop: paints, and installs what connections hand it.

Never touches a socket: each frame it drains the handoff's inbox and applies every
arrival. Pillow imports at module level; ImGui and OpenGL imports are deferred to
method bodies, so unit tests can import this without a GPU (``run()`` needs one).
"""

from __future__ import annotations

import functools
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from punt_lux.display.arrival_applier import ArrivalApplier
from punt_lux.display.auto_click import AutoClicker
from punt_lux.display.client_queries import ClientQueries
from punt_lux.display.content_fits import ContentFits
from punt_lux.display.dock_bar import DockBar
from punt_lux.display.frame_intake import FrameIntake
from punt_lux.display.frame_placement import FramePlacement
from punt_lux.display.frame_presentation import FramePresentation, Gesture
from punt_lux.display.frame_smoothness import FrameSmoothness
from punt_lux.display.frame_turn import FrameTurn
from punt_lux.display.handoff import Handoff
from punt_lux.display.interaction_delivery import InteractionDelivery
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
from punt_lux.display.window_chrome import WindowChrome
from punt_lux.display.window_settings import WindowSettings
from punt_lux.kernel.tracing import trace
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model import RemoteEventHandlerInvocation, SceneMessage

if TYPE_CHECKING:
    from punt_lux.display.connection.arrivals import SceneArrived
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.replica.retired_elements import RetiredElements
    from punt_lux.display.window_lifecycle import WindowLifecycle
    from punt_lux.wire.model.identity import HubId, HubScopedKey

logger = logging.getLogger(__name__)


class RenderLoop:
    """The ImGui render loop, fed by the connection thread through a handoff."""

    _socket_path: Path
    _intake: FrameIntake
    _scenes: SceneReplica
    _addressing: AddressRendering
    _event_queue: list[RemoteEventHandlerInvocation]
    _interaction_delivery: InteractionDelivery
    _pending: PendingInteractions
    _textures: TextureCache
    _menus: MenuReplica
    _frame_info_button: FrameInfoButton
    _content_fits: ContentFits
    _fit_all_frames: bool
    _settings: WindowSettings
    _test_auto_click: bool
    _current_scene: HubScopedKey | None  # None outside any scene's paint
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
        terminals = TerminalActivity.install(handoff)
        self._scenes = SceneReplica(
            popups=popups,
            on_scene_replaced=self._drain_stale_events,
            on_terminals_held=TerminalActivity.retain,
        )
        # Inline import keeps this off efferent coupling.
        from punt_lux.display.replica.address_rendering import AddressRendering

        self._addressing = AddressRendering()
        self._settings = WindowSettings()
        self._fit_all_frames = False
        self._smoothness = FrameSmoothness.standard()
        self._menus = MenuReplica(
            emit_event=self._emit_event,
            on_raise_frame=self._raise_frame,
            get_frames=lambda: self._scenes.frames,
            own=OwnMenus(
                settings=self._settings,
                get_frames=lambda: self._scenes.frames,
                get_docked=self._scenes.docked_frames,
                addressing=self._addressing,
                on_clear_all=self._clear_all,
                on_fit_all=self._request_fit_all,
                on_raise_frame=self._raise_frame,
                on_open_performance=self._smoothness.open_window,
                chrome=WindowChrome(),
            ),
        )
        self._content_fits = ContentFits()
        self._frame_info_button = FrameInfoButton(
            frame_for=self._scenes.frame, facts_for=self._scenes.owner_facts_for
        )
        self._query_router = QueryRouter(self._scenes, handoff.log)
        self._query_router.register_handler("list_menus", self._menus.inventory_report)
        self._interaction_delivery = InteractionDelivery(
            handoff=handoff, scenes=self._scenes
        )
        # Inline import keeps this off efferent coupling.
        from punt_lux.display.json_decode_sentinel import JsonDecodeSentinel

        self._luxd_factory = JsonDecodeSentinel.install()
        self._event_queue = []
        self._pending = PendingInteractions() if pending is None else pending
        self._textures = TextureCache()
        self._test_auto_click = test_auto_click
        self._current_scene = None
        self._setup = DisplaySetup(self._query_router.record_error)
        self._imgui_renderer_factory = ImGuiRendererFactory(
            widget_state=self._scenes.blank_widget_state(),  # swapped per scene
            popups=popups,
            texture_cache=self._textures,
            # Display-tier emit is a no-op; interactions route to the Hub.
            emit=lambda _msg: None,
            markdown_host=self._setup.markdown_host,
        )

        # Register display-specific query handlers that need ImGui state.
        self._queries = ClientQueries(
            handoff=handoff,
            query_router=self._query_router,
            scenes=self._scenes,
            geometry=self._imgui_renderer_factory.geometry.recorder,
            settings=self._settings,
            screenshot_dir=self._socket_path.parent / "screenshots",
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
            delivery=self._interaction_delivery,
            pending=self._pending,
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

    def _drain_stale_events(self, retired: RetiredElements) -> None:
        """Drop queued and held interactions for removed elements -- both queues."""
        self._event_queue, evicted = self._pending.drain_elements(
            self._event_queue, retired
        )
        self._scenes.compensate(evicted)

    # -- public entry point ------------------------------------------------

    def run(self) -> None:
        """Open the window and paint until it closes (blocking -- ImGui owns the loop).

        The process that owns the connection thread has already claimed the socket
        and started serving before this is called.
        """
        from imgui_bundle import immapp

        runner_params = DisplaySetup.parameters()
        runner_params.callbacks.show_menus = self._menus.show_menus
        runner_params.callbacks.post_init = self._on_post_init
        runner_params.callbacks.show_gui = functools.partial(
            self._turn.run,
            self._intake.begin_frame,
            TerminalActivity.pump,
            self._render_scene,
            self._flush_events,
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

    def _clear_all(self) -> None:
        """Discard all frames, scenes, and widget state from the menu callback."""
        self._scenes.dispose_all_frames()
        self._handle_clear()

    def _raise_frame(self, frame_id: str, hub: HubId) -> None:
        """Raise a replicated menu's frame in its owning Hub's scope."""
        self._scenes.raise_frame(frame_id, hub)

    def _request_fit_all(self) -> None:
        """Request a fit-all layout from the menu."""
        self._fit_all_frames = True

    def _on_exit(self) -> None:
        """Release graphics resources before the window closes."""
        TerminalActivity.close()
        self._textures.cleanup()
        self._intake.window_closing()
        logger.info("Display server stopped")

    # -- menu bar ----------------------------------------------------------

    def _handle_clear(self) -> None:
        """Drop all scenes and reset per-frame state — the World-menu 'clear all'."""
        self._scenes.compensate(self._pending.evict_all())
        self._scenes.clear_all()
        self._event_queue.clear()
        self._imgui_renderer_factory.widget_state = self._scenes.blank_widget_state()

    @trace
    def _emit_event(self, event: RemoteEventHandlerInvocation) -> None:
        """Stamp the painting scene and its Hub, and queue for delivery to the Hub.

        D21: the display dispatches no interactions locally. The
        ``remote_dispatch`` handler on each element sends the
        ``RemoteEventHandlerInvocation`` to the Hub, where the real handler
        fires. This method is the socket-send path the ``remote_dispatch``
        closure captures.

        A menu-sourced event already carries its own routing hint
        (``hub_token``) and no scene -- stamping the painting scene onto it
        would make it look scene-owned and defeat that routing (W6), so the
        stamp is skipped whenever ``hub_token`` is set.
        """
        self._event_queue.append(
            self._interaction_delivery.stamped(event, self._current_scene)
        )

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
        self._imgui_renderer_factory.receive(msg, self._emit_event)

    def _auto_click_buttons(self, msg: SceneMessage, hub: HubId) -> None:
        """Enqueue synthetic interactions for testable elements (test mode).

        Synthetic events run BEFORE the first render loop assigns
        ``self._current_scene`` from ``_render_framed_scene``.
        Without stamping the scene here, ``_emit_event`` would queue the
        event with no scene or Hub and the Hub could never resolve which
        scene the synthetic click belongs to. Save / restore the prior value
        so the render loop's later assignment is undisturbed.
        """
        prior_scene = self._current_scene
        self._current_scene = self._scenes.scene_key(hub, msg.id)
        try:
            AutoClicker(self._emit_event).click_all(msg)
        finally:
            self._current_scene = prior_scene

    # -- rendering ---------------------------------------------------------

    def _render_scene(self) -> None:
        from imgui_bundle import imgui

        imgui.get_style().font_scale_main = self._settings.font_scale

        DisplaySetup.background(imgui)
        self._imgui_renderer_factory.popups.begin_frame()

        # World menu: background click to toggle, floating panel.
        self._menus.check_world_menu_background_click(imgui)
        self._menus.render_world_panel(imgui)
        self._smoothness.render_window(imgui)

        # Every scene renders inside a frame (workspace model); there is no
        # unframed scene surface — the Hub frames every scene at the boundary.
        self._render_frames(imgui)

        # Info popup in ImGui's popup layer, above its frame: after the frames, so
        # a glyph press sees it still open on the frame ImGui shuts it.
        self._frame_info_button.render_popup(imgui)

        # Promote this frame's rects into the snapshot the next frame's query
        # reads (that query runs in poll_clients before the next render).
        self._imgui_renderer_factory.geometry.complete()

    _resolve_frame_flags = staticmethod(FramePresentation.flags)

    def _apply_fit_all(self) -> bool:
        """Undock every frame and tile them."""
        if not self._fit_all_frames:
            return False
        self._fit_all_frames = False
        for frame in self._scenes.docked_frames():
            frame.restore()
        return True

    def _render_single_frame(
        self, frame: Frame, imgui: Any, placement: FramePlacement
    ) -> tuple[Gesture, bool]:
        """Render a frame; return the window gesture the user made and hover state."""
        label = self._addressing.frame_window_label(frame)
        placement.place(frame, imgui, label)
        if self._scenes.consume_focus(frame.frame_id):
            imgui.set_next_window_focus()
            logger.info("raise frame=%s applied", frame.frame_id)
        win_flags = self._resolve_frame_flags(frame, imgui)
        # A close button only where the frame's declaration lets the user end
        # it; the collapse triangle always docks.
        p_open = True if frame.end_button.offered else None
        expanded, still_open = imgui.begin(label, p_open, win_flags)
        placement.keep_fitted(frame, imgui)
        hovered = imgui.is_window_hovered(
            imgui.HoveredFlags_.root_and_child_windows.value
        )
        gesture = FramePresentation.gesture(imgui, expanded=expanded, open_=still_open)
        if gesture != "none":
            imgui.end()
            return gesture, hovered
        frame.end_button.painted()
        if expanded:
            self._frame_info_button.render(frame, imgui)
            with placement.item_width(frame, imgui):
                self._render_frame_contents(frame, imgui)
        # Record the painted rect after contents lay out, so an auto-resized frame
        # captures its final size, not a stale one. Display-local, never Hub state.
        self._imgui_renderer_factory.geometry.record_frame(frame.frame_id)
        imgui.end()
        return "none", hovered

    def _render_frames(self, imgui: Any) -> None:
        """Render each frame as an ImGui inner window."""
        sm = self._scenes
        region = imgui.get_content_region_avail()
        placement = FramePlacement.for_pass(
            region,
            fitting=self._apply_fit_all(),
            frames=sm.on_screen_frames(),
            fits=self._content_fits,
            imgui=imgui,
        )

        minimized_frames: list[str] = []
        any_frame_hovered = False
        for frame in placement.frames:
            result, hovered = self._render_single_frame(frame, imgui, placement)
            any_frame_hovered = any_frame_hovered or hovered
            if result == "minimized":
                minimized_frames.append(frame.frame_id)
            elif result == "ended":
                self._emit_event(frame.end_request())
        for fid in minimized_frames:
            sm.minimize(fid)
        # Dock bar for docked frames.
        DockBar(imgui, sm, self._addressing).render(any_frame_hovered=any_frame_hovered)

    def _render_frame_contents(self, frame: Frame, imgui: Any) -> None:
        """Render scenes inside a frame.

        Layout modes:
        - ``"tab"`` (default): multiple scenes as tabs, one visible at a time.
        - ``"stack"``: all scenes stacked vertically with collapsing headers.
        """
        if not frame.scenes:
            return
        if len(frame.scenes) == 1:
            scene_id = frame.scene_order[0]
            self._render_framed_scene(frame, scene_id)
            return
        if frame.hints.layout == "stack":
            self._render_frame_stack(frame, imgui)
        else:
            self._render_frame_tabs(frame, imgui)

    def _render_frame_tabs(self, frame: Frame, imgui: Any) -> None:
        """Render multi-scene frame as tabs."""
        if imgui.begin_tab_bar(f"##frame_tabs_{frame.frame_id}"):
            closed_tabs: list[str] = []
            for scene_id in list(frame.scene_order):
                scene = frame.scenes[scene_id]
                label = scene.title or scene_id
                closable = True
                selected, tab_open = imgui.begin_tab_item(
                    f"{label}##{scene_id}", closable
                )
                if selected:
                    frame.active_tab = scene_id
                    self._render_framed_scene(frame, scene_id)
                    imgui.end_tab_item()
                if tab_open is not None and not tab_open:
                    closed_tabs.append(scene_id)
            imgui.end_tab_bar()
            for sid in closed_tabs:
                self._scenes.departure.of_dismissal(frame, sid)

    def _render_frame_stack(self, frame: Frame, imgui: Any) -> None:
        """Render multi-scene frame as vertically stacked collapsing headers.

        Unlike tab layout, stack layout has no per-scene close affordance.
        Scenes represent live data feeds (e.g. per-repo status) and are
        managed programmatically, not dismissed by the user.
        """
        for scene_id in list(frame.scene_order):
            scene = frame.scenes[scene_id]
            label = scene.title or scene_id
            flags = imgui.TreeNodeFlags_.default_open.value
            if imgui.collapsing_header(f"{label}##{scene_id}", flags=flags):
                imgui.push_id(scene_id)
                self._render_framed_scene(frame, scene_id)
                imgui.pop_id()

    def _render_framed_scene(self, frame: Frame, scene_id: str) -> None:
        """Render a scene's elements inside a frame."""
        ws = self._scenes.widget_state_for(scene_id, frame.hub)
        self._imgui_renderer_factory.enter_scene(frame.hub, scene_id, ws)
        # ``_emit_event`` stamps the Hub and scene from ``self._current_scene``
        # for any RemoteEventHandlerInvocation naming neither — without this
        # assignment, clicks inside framed scenes would carry whatever a prior
        # frame's render last set (stale or None), and the Hub could never
        # resolve which scene the click belongs to.
        self._current_scene = self._scenes.scene_key(frame.hub, scene_id)
        self._turn.scene_painted(scene_id)
        scene = frame.scenes[scene_id]
        # Every kind is an Element-ABC subclass, so painting is one render() call.
        try:
            for elem in scene.elements:
                elem.render()
        finally:
            self._imgui_renderer_factory.popups.leave_scene()

    # -- event flushing ----------------------------------------------------

    def _record_queued_events(self) -> None:
        """Copy queued events into the introspection ring buffer."""
        for event in self._event_queue:
            self._query_router.record_event(event.to_log_entry())

    def _flush_events(self) -> None:
        """Offer queued interactions to the connection thread; hold the rest."""
        if not self._event_queue and self._pending.is_empty:
            return
        self._record_queued_events()
        now = time.monotonic()
        self._pending.admit(self._event_queue, now)
        self._event_queue.clear()
        expired = self._pending.expire(now)
        self._interaction_delivery.offer_due(self._pending, now)
        self._scenes.compensate(expired)
