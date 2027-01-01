"""Network-order length prefix for one bounded Room message."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, final


@final
@dataclass(frozen=True, slots=True)
class RoomFrame:
    """One nonempty frame, including its application discriminator."""

    LIMIT: ClassVar[int] = 256 * 1024
    payload: bytes

    def __post_init__(self) -> None:
        self._checked(len(self.payload))

    @classmethod
    def _checked(cls, size: int) -> int:
        if not 1 <= size <= cls.LIMIT:
            raise ValueError("invalid Room frame length")
        return size

    @classmethod
    def length(cls, prefix: bytes) -> int:
        """Validate the header before reading or allocating the body."""
        if len(prefix) != 4:
            raise ValueError("invalid Room frame header")
        return cls._checked(int.from_bytes(prefix))

    def encode(self) -> bytes:
        """Prefix the payload with its four-byte length."""
        return len(self.payload).to_bytes(4) + self.payload
