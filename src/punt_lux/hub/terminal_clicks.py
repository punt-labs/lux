"""Resolve a terminal action against the window the user actually clicked."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.scope import ClickedWindow, Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.room_visits import RoomVisits
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.ids import ElementId, SceneId


@final
@dataclass(frozen=True, slots=True)
class TerminalClicks:
    """Capture before queueing. Recheck the same element and lifetime at use."""

    store: HubDisplay
    visits: RoomVisits

    def bind(self, scene: SceneId, element: ElementId, session: str) -> Scope | None:
        """Bind the actual terminal under the same lock as event dispatch."""
        with self.store.write_lock():
            owner = self._owner(scene, element, session)
            origin = TerminalOrigin.parse(session)
            if owner is None or not origin:
                return None
            frames = self.store.frames
            frame = frames.presentation_for(scene).frame_id
            room = self.store.rooms.frame_room(frame)
            if not room:
                return None
            scope = Scope.on_behalf_of(owner).from_terminal(origin)
            window = ClickedWindow(
                frame,
                frames.generation_of(frame),
                scene,
                element,
                room,
                self.visits.click_revision(scope, frame),
            )
            return scope.at_window(window)

    def current(self, scope: Scope, clicked: ClickedWindow) -> bool:
        """Check the original showing, even if the terminal name was reused."""
        frames = self.store.frames
        return (
            scope.provenance == "on_behalf_of"
            and frames.generation_of(clicked.frame) == clicked.generation
            and frames.presentation_for(clicked.scene).frame_id == clicked.frame
            and self.visits.click_revision(scope, clicked.frame) == clicked.revision
            and self._owner(clicked.scene, clicked.element, scope.origin.session)
            == scope.connection_id
            and self.store.rooms.frame_room(clicked.frame) == clicked.room
        )

    def _owner(
        self, scene: SceneId, element: ElementId, session: str
    ) -> ConnectionId | None:
        try:
            terminal = self.store.resolve(scene, element)
            if isinstance(terminal, TerminalElement) and terminal.session == session:
                return self.store.owner_of(scene, element)
        except LookupError:
            return None
        return None
