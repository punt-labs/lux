"""Local Room membership reported by one Hub."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class RoomStatus(BaseModel):
    """Give the caller's Room and its local participants only."""

    model_config = ConfigDict(frozen=True)
    room_id: str | None
    local: tuple[str, ...]
