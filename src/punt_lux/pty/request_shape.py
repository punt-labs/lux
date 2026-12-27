"""What a `new` asks for, apart from its id and retry token."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from punt_lux.pty.session_refusal import SessionRejectedError

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.wire.stream.new_request import NewRequest


@dataclass(frozen=True, slots=True)
class RequestShape:
    """A retry token names one request; repeating it for another is refused."""

    label: str
    launcher: str
    cols: int
    rows: int

    @classmethod
    def of(cls, request: NewRequest) -> Self:
        """Return what ``request`` asks for."""
        return cls(request.label, request.launcher, request.cols, request.rows)

    def record(self) -> dict[str, object]:
        """Return the request for a hand-over."""
        return {
            "label": self.label,
            "launcher": self.launcher,
            "cols": self.cols,
            "rows": self.rows,
        }

    @classmethod
    def from_record(cls, fields: RecordFields) -> Self:
        """Take back the request a hand-over record holds."""
        return cls(
            fields.text("label"),
            fields.text("launcher"),
            fields.integer("cols"),
            fields.integer("rows"),
        )

    def require_repeat_of(self, original: Self) -> None:
        """Accept this request as a retry of ``original``.

        Raises:
            SessionRejectedError: The token was used for a different request.
        """
        if self != original:
            raise SessionRejectedError(
                "retry token was used for a different request; use a new token"
            )
