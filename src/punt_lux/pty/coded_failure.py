"""An exception that names its own reply category and whether to retry."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.wire.stream.failure_code import FailureCode


@runtime_checkable
class CodedFailure(Protocol):
    """A failure the daemon can turn into a reply without guessing."""

    @property
    def failure(self) -> tuple[FailureCode, bool]:
        """The reply ``(code, retryable)`` for this failure."""
        ...
