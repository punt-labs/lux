"""Attribution recorded by the Hub for one frame lifetime."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from punt_lux.wire.model.client_identity import ClientIdentity


class FrameProvenance(BaseModel):
    """Public publisher facts, independent of the frame body and placement."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    host: str
    client: str
    passive: bool
    project: str | None = Field(default=None, exclude_if=lambda value: value is None)

    @classmethod
    def published_by(cls, identity: ClientIdentity, *, passive: bool) -> Self:
        """Keep the project label without exposing a checkout path."""
        return cls(
            host=identity.host,
            client=identity.name,
            project=identity.project_name if identity.repo else None,
            passive=passive,
        )
