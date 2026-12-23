"""A response to an explicit wake consent request on a notice socket."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["InboxCheckpoint"]


class InboxCheckpoint(BaseModel):
    """The latest queue revision when the Hub received an opt-in request."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    kind: Literal["checkpoint"] = "checkpoint"
    id: int = Field(ge=1, le=9007199254740991)
    revision: int = Field(ge=0)
