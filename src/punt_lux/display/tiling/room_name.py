"""RoomName -- what the user calls a Room."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, final

__all__ = ["RoomName"]


@final
@dataclass(frozen=True, slots=True)
class RoomName:
    """A Room's name, trimmed and at most ``LIMIT`` characters; empty is none."""

    LIMIT: ClassVar[int] = 24

    text: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "text", self.text.strip()[: self.LIMIT].rstrip())

    def __bool__(self) -> bool:
        return bool(self.text)
