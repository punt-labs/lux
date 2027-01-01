"""ReplicaFramePort -- the tiling layout's view of the frames the replica holds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.keyboard_acceptance import KeyboardAcceptance
from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.display.room_updates import RoomUpdates
from punt_lux.display.terminal.daemon_terminal import DaemonTerminal
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.tiling.frame_port import FramePort
from punt_lux.display.tiling.tile_layout import TileLayout
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.replica import SceneReplica
    from punt_lux.display.settings import Choice
    from punt_lux.display.tiling.place_memory import PlaceMemory
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.stream.rename_request import RenameAnswer

__all__ = ["ReplicaFramePort"]


@final
class ReplicaFramePort(FramePort):
    """Answer the layout's questions about a frame from the replica's frames.

    A frame the replica no longer holds accepts no keys and cannot be ended; the
    layout forgets such a frame on its next sync.
    """

    _scenes: SceneReplica
    _emit: Callable[[RemoteEventHandlerInvocation], None]
    _acceptance: KeyboardAcceptance
    _updates: RoomUpdates
    __slots__ = ("_acceptance", "_emit", "_scenes", "_updates")

    def __new__(
        cls,
        scenes: SceneReplica,
        emit: Callable[[RemoteEventHandlerInvocation], None],
        save_arrival: Callable[[], None],
    ) -> Self:
        """Build a port over ``scenes``; ``emit`` queues an event for the Hub."""
        self = super().__new__(cls)
        self._scenes = scenes
        self._emit = emit
        self._acceptance = KeyboardAcceptance()
        self._updates = RoomUpdates(scenes, emit, save_arrival)
        return self

    def layout(self, tiling: Choice[bool] | None) -> TileLayout:
        """Build the layout backed by these replicas, optionally retaining tiling."""
        return TileLayout(self, tiling=tiling)

    def reconcile(self, memory: PlaceMemory) -> None:
        """Notify each Hub of its windows' placement changes."""
        self._updates.reconcile(memory)

    def initial_room(self, frame: HubScopedKey) -> str | None:
        """Return the assignment copied when the Hub created a child panel."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held and held.scene_order:
            return held.scenes[held.scene_order[0]].frame_room
        return None

    def generation(self, frame: HubScopedKey) -> FrameGeneration:
        """Read the current showing from the same scene as the placement report."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held and held.scene_order:
            return held.scenes[held.scene_order[0]].frame_generation
        return FrameGeneration.never_shown()

    def restore(self, frame: HubScopedKey) -> None:
        """Resume a saved visible report without changing selection or Room."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held is not None:
            held.restore()

    def accepts_keys(self, frame: HubScopedKey) -> bool:
        """Return whether the frame holds an element that reads typed keys."""
        held = self._scenes.frame(frame.local, frame.hub)
        return held is not None and self._acceptance.accepts_frame(held)

    def can_end(self, frame: HubScopedKey) -> bool:
        """Return whether the frame's declaration lets the user end it."""
        held = self._scenes.frame(frame.local, frame.hub)
        return held is not None and held.end_button.offered

    def holds_terminal(self, frame: HubScopedKey) -> bool:
        """Return whether any scene of the frame shows a terminal."""
        held = self._scenes.frame(frame.local, frame.hub)
        return held is not None and FrameContents.of(held).holds_terminal

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        """Return the frame's ``floating`` flag; unsent, a lone picture floats."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held is None:
            return False
        lone_picture = FrameContents(held.scenes.values()).holds_only_picture
        return held.hints.flags.get("floating", lone_picture)

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        """Return the frames showing the terminal ``frame`` was sent from."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held is None or not held.hints.origin:
            return ()
        walk = SceneTreeWalk()
        return tuple(
            HubScopedKey(other.hub, other.frame_id)
            for other in self._scenes.all_frames()
            if other.hub == frame.hub
            and any(
                held.hints.origin.session in walk.terminal_sessions(scene.elements)
                for scene in other.scenes.values()
            )
        )

    def terminal_of(
        self, frame: HubScopedKey
    ) -> DaemonTerminal | None:  # PY-TS-14 OK: most frames are not a terminal
        """Return the daemon terminal ``frame`` is the window of, if it is one."""
        held = self._scenes.frame(frame.local, frame.hub)
        return None if held is None else DaemonTerminal.of(held)

    def rename(
        self,
        terminal: HubScopedKey,
        label: str,
        answer: Callable[[RenameAnswer], None],
    ) -> None:
        """Ask the owning Hub's terminal daemon to name ``terminal``."""
        RemoteSessions.rename(terminal, label, answer)

    def retitle(self, frame: HubScopedKey, title: str) -> None:
        """Show the daemon's answer before its window is sent again."""
        if (held := self._scenes.frame(frame.local, frame.hub)) is not None:
            held.heading.adopt(title, None)

    def end(self, frame: HubScopedKey) -> None:
        """End the frame, as its close button does."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held is not None:
            self._scenes.departure.of_close(held, self._emit)

    def dock(self, frame: HubScopedKey) -> None:
        """Put the frame away in the dock."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held is not None:
            held.minimize()
