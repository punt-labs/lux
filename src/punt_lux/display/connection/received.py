"""Received -- what one read of a client's stream yielded."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.wire.model import Message

__all__ = ["Received"]


@final
@dataclass(frozen=True, slots=True)
class Received:
    """What one read of a client yielded: frames to handle, and whether to end after."""

    messages: tuple[Message, ...]
    end: str | None = None
