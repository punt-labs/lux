"""Local membership and transient peer observations reported by one Hub."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RemoteParticipant(BaseModel):
    """An opaque client lifetime scoped to its authenticated source Hub."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    hub_id: str = Field(pattern="^[0-9a-f]{32}$")
    lifetime: str = Field(pattern="^[0-9a-f]{32}$")


class RoomStatus(BaseModel):
    """Separate local participant names from transient remote observations."""

    model_config = ConfigDict(frozen=True)
    room_id: str | None
    local: tuple[str, ...]
    remote: tuple[RemoteParticipant, ...] = ()
