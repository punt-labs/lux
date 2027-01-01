"""Local blackboard requests and immutable Hub receipts."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

type BoardKind = Literal["note", "failure", "correction", "proposed_fix"]


class BoardPost(BaseModel):
    """Describe a new fact, retaining the request ID across uncertain retries."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    request_id: str = Field(min_length=1, max_length=128, pattern=r"^\S+$")
    kind: BoardKind
    payload: dict[str, JsonValue]
    parent_id: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_link(self) -> Self:
        """Require a predecessor for a correction or proposed fix."""
        if self.kind in ("correction", "proposed_fix") and not self.parent_id:
            raise ValueError("corrections and proposed fixes require parent_id")
        return self


class BoardRow(BaseModel):
    """Record a committed fact with its process owner and durable origin."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    layout_id: str = Field(min_length=1)
    room_id: str = Field(min_length=1)
    author: str = Field(min_length=1)
    hub_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    sequence: int = Field(strict=True, ge=1, le=2**53 - 1)
    time_us: int = Field(strict=True, ge=0, le=2**53 - 1)
    entry_id: str
    post: BoardPost

    @model_validator(mode="after")
    def validate_id(self) -> Self:
        """Reject an ID inconsistent with the immutable origin and sequence."""
        if self.entry_id != f"{self.hub_id}:{self.sequence:019d}":
            raise ValueError("entry ID does not match origin and sequence")
        return self


class LocalBoard(BaseModel):
    """Return the appended row or the current Room's ordered rows."""

    model_config = ConfigDict(frozen=True)
    room_id: str
    status: Literal["local-only"] = "local-only"
    rows: tuple[BoardRow, ...]

    def render(self) -> str:
        """Keep structured payloads and retry IDs intact for text clients."""
        return self.model_dump_json()
