"""Tell an interaction's kind that it has left the Display for its Hub."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.evicted_compensation import CompensationTable

if TYPE_CHECKING:
    from punt_lux.display.replica import SceneReplica
    from punt_lux.wire.model import RemoteEventHandlerInvocation

__all__ = ["SentInteractionNotice"]


@final
class SentInteractionNotice:
    """Let a sent interaction end the display-side hold its kind put on a widget."""

    _scenes: SceneReplica
    __slots__ = ("_scenes",)

    def __new__(cls, scenes: SceneReplica) -> Self:
        self = super().__new__(cls)
        self._scenes = scenes
        return self

    def left(self, event: RemoteEventHandlerInvocation) -> None:
        """Tell ``event``'s kind it was sent, so a hold on it can end with a push.

        An event naming no scene holds nothing, and a scene with no widget state
        has nothing to release.
        """
        if not event.scene_id:
            return
        state = self._scenes.widget_state_for(event.scene_id, hub_token=event.hub_token)
        if state is not None:
            CompensationTable.for_kind(event.event_kind).left(state, event)
