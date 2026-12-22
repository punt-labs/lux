"""ReplicaFramePort -- the tiling layout's view of the frames the replica holds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.keyboard_acceptance import KeyboardAcceptance
from punt_lux.display.tiling.frame_port import FramePort

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.replica import SceneReplica
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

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
    __slots__ = ("_acceptance", "_emit", "_scenes")

    def __new__(
        cls,
        scenes: SceneReplica,
        emit: Callable[[RemoteEventHandlerInvocation], None],
    ) -> Self:
        """Build a port over ``scenes``; ``emit`` queues an event for the Hub."""
        self = super().__new__(cls)
        self._scenes = scenes
        self._emit = emit
        self._acceptance = KeyboardAcceptance()
        return self

    def accepts_keys(self, frame: HubScopedKey) -> bool:
        """Return whether the frame holds an element that reads typed keys."""
        held = self._scenes.frame(frame.local, frame.hub)
        return held is not None and self._acceptance.accepts_frame(held)

    def can_end(self, frame: HubScopedKey) -> bool:
        """Return whether the frame's declaration lets the user end it."""
        held = self._scenes.frame(frame.local, frame.hub)
        return held is not None and held.end_button.offered

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        """Return whether the frame's flags carry ``floating``."""
        held = self._scenes.frame(frame.local, frame.hub)
        return held is not None and held.hints.flags.get("floating", False)

    def end(self, frame: HubScopedKey) -> None:
        """Ask the Hub to end the frame, as its close button does."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held is not None:
            self._emit(held.end_request())

    def dock(self, frame: HubScopedKey) -> None:
        """Put the frame away in the dock."""
        held = self._scenes.frame(frame.local, frame.hub)
        if held is not None:
            held.minimize()
