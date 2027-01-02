"""A private renderer binding for one scene in a Room screenshot."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.replica import SceneReplica
    from punt_lux.display.settings.split_positions import SplitPositions
    from punt_lux.display.terminal.remote_pools import RemotePools
    from punt_lux.display.texture_cache import TextureCache
    from punt_lux.wire.model.hub_id import HubId
    from punt_lux.wire.model.renderer import Renderer

__all__ = ["RoomScene"]


@dataclass(frozen=True, slots=True)
class _Terminal:
    element: TerminalElement
    draw: Callable[[], None]

    @classmethod
    def from_replica(
        cls, element: TerminalElement, hub: HubId, pools: RemotePools
    ) -> Self:
        # The visible presenter attaches on first paint. A screenshot must
        # neither start that attachment nor borrow another Hub's screen.
        key = HubScopedKey(hub, element.session)
        try:
            session = pools.existing(key)
        except KeyError:
            return cls(element, cls._unavailable)
        if session.is_attached or session.phase is RemotePhase.EXITED:
            return cls(element, session.view.paint_snapshot)
        return cls(element, cls._unavailable)

    @staticmethod
    def _unavailable() -> None:
        imgui.text_unformatted("Terminal unavailable")

    def begin(self) -> bool:
        return imgui.begin_child(
            f"##terminal-{self.element.id}", imgui.ImVec2(0, self.element.height)
        )

    def paint(self) -> None:
        with TerminalFont.worn():
            self.draw()

    def end(self, *, opened: bool) -> None:
        _ = opened
        imgui.end_child()


@final
class RoomScene:
    """Bind a wire copy to disposable state and read-only terminal replicas."""

    __slots__ = ("_factory", "_hub", "_terminals")
    _hub: HubId
    _terminals: RemotePools
    _factory: ImGuiRendererFactory

    def __new__(
        cls,
        hub: HubId,
        terminals: RemotePools,
        textures: TextureCache,
        splits: SplitPositions,
    ) -> Self:
        self = super().__new__(cls)
        self._hub = hub
        self._terminals = terminals
        self._factory = ImGuiRendererFactory(
            widget_state=WidgetState(TableStates()),
            popups=PopupLedger(),
            texture_cache=textures,
            emit=lambda _event: None,
            markdown_host=MarkdownHost.detached(),
            split_positions=splits,
        )
        return self

    def __call__(self, elem: object) -> Renderer:
        if isinstance(elem, TerminalElement):
            return _Terminal.from_replica(elem, self._hub, self._terminals)
        return self._factory(elem)

    def paint(self, source: SceneMessage, scenes: SceneReplica) -> None:
        """Render a fresh tree; never rebind the installed tree or send events."""
        scene = SceneMessage.from_dict(source.to_dict())
        state = scenes.widget_snapshot(HubScopedKey(self._hub, scene.id))
        self._factory.arrival.scene(scene)
        self._factory.popups.begin_frame()
        self._factory.enter_scene(self._hub, scene.id, state)
        try:
            for element in scene.elements:
                element.bind_renderer_factory(self)
                element.wrap_handlers_for_remote(lambda _event: None)
                element.render()
        finally:
            self._factory.popups.leave_scene()
