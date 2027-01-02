"""Give an MCP test session a live window explicitly placed by the Display."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from punt_lux.hub import hub_display, hub_lifecycle
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.tools.server import bind_session
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope

ROOM = "a" * 32


@contextmanager
def unplaced_caller(key: str = "unplaced") -> Generator[Scope]:
    """Identify a live caller without granting a Room."""
    connection = ConnectionId(key)
    scope = Scope.in_process(connection)
    identity = ClientIdentity(kind="mcp-session", name=key)
    binding = bind_session(key, UNOBSERVED)
    try:
        hub_lifecycle.identify(connection, identity, UNOBSERVED)
        assert hub_display.rooms.room_for(scope) is None
        yield scope
    finally:
        binding.release()
        hub_lifecycle.depart(connection)


def place_writer(store: HubDisplay, scope: Scope) -> str:
    """Install an identified writer's window and deliver its placement decision."""
    frame = ConnectionScopedId.compose(scope.connection_id, "writer")
    generation = store.show_scene(
        scope,
        SceneId(frame),
        [TextElement(id="editor", content=str(scope.connection_id))],
        ScenePresentation(frame, "Writer"),
    )
    decision = RoomPlacement(
        layout_id="1" * 32,
        generation=generation,
        serial=1,
        room=ROOM,
        minimized=False,
        user_placed=True,
    )
    assert store.rooms.receive(frame, frame, decision)
    assert store.rooms.room_for(scope) == ROOM
    return frame


@contextmanager
def placed_caller(key: str = "resident") -> Generator[str]:
    """Bind a resident until the test exits, restoring any enclosing session."""
    with unplaced_caller(key) as scope:
        frame = place_writer(hub_display, scope)
        try:
            yield key
        finally:
            hub_display.frames.remove_frame(frame)
