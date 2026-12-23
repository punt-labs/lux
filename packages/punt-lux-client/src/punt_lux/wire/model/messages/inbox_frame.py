"""The payload-free readiness notice for a paired MCP listener."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["InboxFrame"]


class InboxFrame(BaseModel):
    """An advisory queue state, sequenced only within the negotiated socket."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    kind: Literal["inbox"] = "inbox"
    revision: int = Field(ge=1)
    pending: bool
