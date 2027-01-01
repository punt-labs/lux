"""The Display's statement about one showing of a window."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation


class RoomPlacement(BaseModel):
    """Order Display decisions independently of scene refresh and focus."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    generation: FrameGeneration
    serial: int = Field(gt=0)
    room: str = Field(pattern=r"^([0-9a-f]{32})?$")
    layout_id: str = Field(default="", pattern=r"^([0-9a-f]{32})?$")
    minimized: bool
    user_placed: bool = False

    def matches(
        self, generation: FrameGeneration, room: str, *, minimized: bool
    ) -> bool:
        """Ignore repaints that carry no placement change."""
        return (
            self.generation == generation
            and self.room == room
            and self.minimized == minimized
        )

    def conflicts_with(self, prior: RoomPlacement | None) -> bool:
        """Reject two distinct decisions claiming the same showing and serial."""
        return (
            prior is not None
            and (self.generation, self.serial) == (prior.generation, prior.serial)
            and prior != self
        )

    def supersedes(self, prior: RoomPlacement | None) -> bool:
        """Accept only newer decisions within a showing."""
        return (
            prior is None
            or self.generation != prior.generation
            or self.serial > prior.serial
        )

    def event(
        self, frame: str, scene: str, hub_token: str
    ) -> RemoteEventHandlerInvocation:
        """Address the decision to the owning Hub only."""
        return RemoteEventHandlerInvocation(
            element_id=frame,
            scene_id=scene,
            hub_token=hub_token,
            action="room_placement",
            event_kind="room_placement",
            value=self.model_dump(),
        )
