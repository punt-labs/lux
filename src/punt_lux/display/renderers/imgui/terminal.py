"""ImGuiTerminalRenderer — SPIKE adapter for ``TerminalElement``.

Paints the element's session in a child window: ``height`` points tall, or
the rest of the frame when ``height`` is 0. The session is looked up (and
started on first use) by name in ``RemoteSessions``. The render loop pumps
its daemon connection before painting; this adapter only draws.
"""

from __future__ import annotations

from typing import final

from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.terminal.presenter import TerminalPresenter
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.path_interaction import PathClicked

__all__ = ["ImGuiTerminalRenderer"]


@final
class ImGuiTerminalRenderer(LeafRenderer[TerminalElement]):
    """Paint a ``TerminalElement``'s live session with the terminal font."""

    __slots__ = ()

    def _paint_widget(self) -> None:
        # The path is program output, and a refused event would raise mid-frame.
        if PathClicked.accepts(path := TerminalPresenter.paint(self._elem)):
            self._open(path)

    def _open(self, path: str) -> None:
        """Announce a clicked path to the Hub whose frame is painting the terminal."""
        scene = self._factory.popups.scene
        self._elem.fire(
            PathClicked(
                scene_id=SceneId(scene.local),
                element_id=ElementId(self._elem.id),
                owner_id=ClientId("__display__"),
                path=path,
                hub_token=scene.hub.wire_token,
            )
        )
