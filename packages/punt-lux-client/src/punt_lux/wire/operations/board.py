"""Local blackboard requests and immutable Hub receipts."""

from __future__ import annotations

import json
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

    def canonical(self) -> str:
        """Compare retry contents independent of JSON key order."""
        return json.dumps(self.model_dump(), sort_keys=True, allow_nan=False)


class BoardRow(BaseModel):
    """Record a committed fact with its process owner and durable origin."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    room_id: str
    author: str
    hub_id: str
    sequence: int
    time_ns: int
    entry_id: str
    post: BoardPost

    def matches(self, room_id: str, author: str, post: BoardPost) -> bool:
        """Recognize an exact replay by the original process in the same Room."""
        return (self.room_id, self.author, self.post.canonical()) == (
            room_id,
            author,
            post.canonical(),
        )


class LocalBoard(BaseModel):
    """Return the appended row or the current Room's ordered rows."""

    model_config = ConfigDict(frozen=True)
    room_id: str
    status: Literal["local-only"] = "local-only"
    rows: tuple[BoardRow, ...]

    def render(self) -> str:
        """Keep structured payloads and retry IDs intact for text clients."""
        return self.model_dump_json()
