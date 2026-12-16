"""ImGuiRendererFactory — surface-shared mediator for ImGui per-kind renderers.

Constructed once at Display startup with the Display-tier shared state; it
dispatches by element type to the per-kind adapter and shares one tooltip pass.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.display.geometry_capture import GeometryCapture
from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter
from punt_lux.display.renderers.imgui.bindings import ImGuiRendererBindings
from punt_lux.display.renderers.imgui.plot_audit import PlotAudit
from punt_lux.display.renderers.imgui.popup_arbiter import PopupArbiter
from punt_lux.display.renderers.tooltip_painter import TooltipPainter
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.markdown_links import MarkdownLinks
    from punt_lux.display.replica.popup_ledger import PopupLedger
    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.display.texture_cache import TextureCache
    from punt_lux.wire.model import Element, RemoteEventHandlerInvocation, SceneMessage
    from punt_lux.wire.model.identity import HubId
    from punt_lux.wire.model.renderer import Emit, Renderer

__all__ = ["ImGuiRendererFactory"]

# One stateless painter serves every element's shared hover-tooltip pass.
_TOOLTIP = TooltipPainter()


class ImGuiRendererFactory:
    """Resolve an Element to its ImGui Renderer adapter."""

    _widget_state: WidgetState
    _popups: PopupArbiter
    _texture_cache: TextureCache
    _emit: Emit
    # Element type -> adapter; per factory because the markdown adapter is bound
    # to the Display's one link router.
    _dispatch: tuple[tuple[type, Callable[..., Renderer]], ...]
    # The one geometry capture the render loop writes and a query reads; owned
    # here so a window-like adapter records through ``geometry`` directly.
    _geometry: GeometryCapture
    # Built with the factory, at Display startup, so a binding whose bar signature
    # cannot be read fails there rather than on the first bar plot painted.
    _bar_plotter: BarSeriesPlotter
    _plot_audit: PlotAudit

    def __new__(
        cls,
        *,
        widget_state: WidgetState,
        popups: PopupLedger,
        texture_cache: TextureCache,
        emit: Emit,
        markdown_links: MarkdownLinks,
    ) -> Self:
        self = super().__new__(cls)
        self._widget_state = widget_state
        self._popups = PopupArbiter(popups)
        self._texture_cache = texture_cache
        self._emit = emit
        self._dispatch = ImGuiRendererBindings.table(markdown_links)
        self._geometry = GeometryCapture()
        self._bar_plotter = BarSeriesPlotter()
        self._plot_audit = PlotAudit(self._bar_plotter)
        return self

    @property
    def widget_state(self) -> WidgetState:
        """Return the per-scene widget state the factory mediates access to."""
        return self._widget_state

    @widget_state.setter
    def widget_state(self, value: WidgetState) -> None:
        """Bind renderers to the active scene's shared widget state."""
        self._widget_state = value

    def enter_scene(
        self,
        hub: HubId,
        scene_id: str,
        widget_state: WidgetState | None,  # PY-TS-14: a scene with no state yet
    ) -> None:
        """Bind the shared renderers to the scene about to render.

        Its widget state, its popup slots and its geometry capture all follow the
        scene being painted; a scene with no widget state keeps the last one.
        """
        if widget_state is not None:
            self._widget_state = widget_state
        self._popups.enter_scene(HubScopedKey(hub, scene_id))
        self._geometry.enter_scene(scene_id)

    def leave_scene(self) -> None:
        """End the painted scene's binding: nothing is being painted until the next."""
        self._popups.leave_scene()

    @property
    def scene(self) -> HubScopedKey:
        """Return the Hub-scoped scene being painted, for an event it addresses."""
        return self._popups.scene

    @property
    def popups(self) -> PopupArbiter:
        """Return the arbiter every popup renderer opens through."""
        return self._popups

    @property
    def texture_cache(self) -> TextureCache:
        """Return the texture cache shared across renderers."""
        return self._texture_cache

    @property
    def emit(self) -> Emit:
        """Return the Display-tier emit channel (a no-op; clicks route to Hub)."""
        return self._emit

    @property
    def bar_plotter(self) -> BarSeriesPlotter:
        """Return the plotter every bar series in a plot is drawn through."""
        return self._bar_plotter

    def receive(
        self,
        msg: SceneMessage,
        send: Callable[[RemoteEventHandlerInvocation], None],
    ) -> None:
        """Install a scene that arrived: bind this factory, wrap handlers, audit plots.

        Each top-level element and its subtree get this factory and
        ``remote_dispatch`` wrapping; plot defects are logged here, once per
        arrival, so that painting never logs.
        """
        for elem in msg.elements:
            elem.bind_renderer_factory(self)
            elem.wrap_handlers_for_remote(send)
        self._plot_audit.scene(msg)

    @property
    def geometry(self) -> GeometryCapture:
        """Return the render loop's geometry capture — one per Display."""
        return self._geometry

    @staticmethod
    def apply_tooltip(elem: Element) -> None:
        """Paint ``elem``'s shared generic hover tooltip, if it has one."""
        _TOOLTIP.paint(elem)

    def __call__(self, elem: object) -> Renderer:
        """Return the ImGui adapter for ``elem``, or raise if unsupported."""
        for element_type, adapter in self._dispatch:
            if isinstance(elem, element_type):
                return adapter(elem, self)
        msg = f"no imgui renderer for {type(elem).__name__}"
        raise ValueError(msg)
