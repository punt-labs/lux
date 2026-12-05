"""The token that lets a caller retry a `new` without launching twice."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from punt_lux.wire.stream.control_fields import ControlError, ControlFields


@dataclass(frozen=True, slots=True)
class RetryToken:
    """A validated retry token.

    A caller whose `new` ended with an unknown outcome sends the same token
    again, and the daemon answers with the terminal the first request started
    rather than starting a second. Empty means the caller asked for no such
    protection.
    """

    text: str
    FIELD: ClassVar[str] = "token"
    MAX_LENGTH: ClassVar[int] = 64
    SHAPE: ClassVar[re.Pattern[str]] = re.compile(r"[A-Za-z0-9_.-]*")

    def __post_init__(self) -> None:
        if len(self.text) > self.MAX_LENGTH or self.SHAPE.fullmatch(self.text) is None:
            raise ControlError(
                f"{self.FIELD} must be at most {self.MAX_LENGTH} letters, digits, "
                "dots, dashes or underscores"
            )

    @classmethod
    def requested(cls, fields: ControlFields) -> RetryToken:
        """Read the ``token`` field of a request; empty is no protection."""
        return cls(fields.text(cls.FIELD, cls.MAX_LENGTH))
