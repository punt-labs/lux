"""ShowOutcomeReply — a door's JSON answer about a show, read as a typed outcome."""

from __future__ import annotations

from typing import Self, final

from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.show_outcome import ShowOutcome

__all__ = ["ShowOutcomeReply"]


@final
class ShowOutcomeReply:
    """What a door returned for a show request: a JSON outcome, or the refusal."""

    _body: dict[str, object] | OpError
    __slots__ = ("_body",)

    def __new__(cls, body: dict[str, object] | OpError) -> Self:
        self = super().__new__(cls)
        self._body = body
        return self

    def read(self) -> ShowOutcome | OpError:
        """Return the typed outcome, or the refusal unchanged."""
        if isinstance(self._body, OpError):
            return self._body
        return ShowOutcome.model_validate(self._body)
