"""Requests the daemon declined, each naming the category the caller needs."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from punt_lux.wire.stream.coded_failure import CodedFailure

if TYPE_CHECKING:
    from punt_lux.wire.stream.failure_code import FailureCode


class SessionRefusalError(ValueError, CodedFailure):
    """The daemon declined a request before it took effect.

    A subclass fixes ``CODE``, which says why in the protocol's terms, so a relay
    can tell a request that was refused from one whose outcome is unknown.
    """

    CODE: ClassVar[FailureCode]

    @property
    def code(self) -> FailureCode:
        """The category of this refusal."""
        return self.CODE

    @property
    def failure(self) -> tuple[FailureCode, bool]:
        """The reply category; a refusal never takes effect, so it is not retried."""
        return self.CODE, False


class SessionRejectedError(SessionRefusalError):
    """The request is well formed but the daemon's state does not allow it."""

    CODE: ClassVar[FailureCode] = "rejected"


class SessionNotFoundError(SessionRefusalError):
    """The request names a session or launcher the daemon does not have."""

    CODE: ClassVar[FailureCode] = "not_found"


class SessionError(RuntimeError, CodedFailure):
    """A named-session operation could not be completed; it may be retried.

    ``CODE`` is ``rejected``: the daemon declined the operation and nothing ran.
    ``RETRYABLE`` says the same operation may succeed later.
    """

    CODE: ClassVar[FailureCode] = "rejected"
    RETRYABLE: ClassVar[bool] = True

    @property
    def code(self) -> FailureCode:
        """The category of this refusal."""
        return self.CODE

    @property
    def failure(self) -> tuple[FailureCode, bool]:
        """The reply category and whether the same operation may be retried."""
        return self.CODE, self.RETRYABLE


class UnknownSessionError(SessionError):
    """The operation names a session the daemon does not hold; retrying cannot help."""

    CODE: ClassVar[FailureCode] = "not_found"
    RETRYABLE: ClassVar[bool] = False
