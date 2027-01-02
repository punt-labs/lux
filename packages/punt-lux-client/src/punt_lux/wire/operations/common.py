"""The shared discriminated error every operation may return."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from pydantic import ValidationError
    from pydantic_core import ErrorDetails

__all__ = ["DISPLAY_NOT_RUNNING", "OpError", "OpErrorCode"]

# The reason of a ``display_unavailable`` error when the Hub has no display to talk to:
# none is running, or it could not be reached, did not answer or closed the connection.
# A display the Hub refused gets its own reason under the same code.
DISPLAY_NOT_RUNNING = "display is not running"

# The closed set a caller branches on; the reason is the human sentence.
OpErrorCode = Literal[
    "display_unavailable",  # no display is running, or the Hub refused it
    "timeout",  # a proxied round-trip exceeded its bound
    "rejected",  # the engine refused the caller's request
    "invalid_request",  # the request itself did not type-check
    "not_found",  # the named scene or resource does not exist
    "fault",  # an engine-side failure: a malformed display reply, unreadable config
    "identification_required",  # the caller must identify before this operation
    "push_required",  # nothing can reach the caller: it needs a listen leg or an inbox
    "provider_unavailable",  # no client serves the service on the addressed host
    "provider_lost",  # the serving client's session ended before it answered
]


_CLEARS_BY_WAITING: frozenset[OpErrorCode] = frozenset({"push_required"})


class OpError(BaseModel):
    """Report an operation failure with a machine-readable code and reason.

    Tagged ``kind="error"`` so a discriminated result cannot be both a success and
    a failure at once. ``reason`` carries the bare cause with no surface wording;
    each adapter adds its own prefix when it renders a legacy status line.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["error"] = "error"
    code: OpErrorCode
    reason: str
    retryable: bool = False

    def may_clear(self) -> bool:
        """Return whether waiting can make the same request succeed.

        A refusal that cannot clear is final: the caller stops retrying it.
        """
        return self.retryable or self.code in _CLEARS_BY_WAITING

    def frame_gone(self) -> bool:
        """Return whether the refusal says the scene is gone, so updating must stop.

        ``rejected`` says the opposite: the frame is still shown.
        """
        return self.code == "not_found"

    @classmethod
    def from_validation(cls, exc: ValidationError) -> OpError:
        """Build an ``invalid_request`` from a Pydantic failure, naming the field."""
        return cls(code="invalid_request", reason=cls.describe(exc.errors()[0]))

    @classmethod
    def identification_required(cls, reason: str) -> OpError:
        """Build the challenge an operation returns to a caller that has not identified.

        The analogue of a 401/403: the caller learns from the response that the
        operation needs an identity, and identifies before retrying.
        """
        return cls(code="identification_required", reason=reason)

    @classmethod
    def from_reply(cls, exc: ValidationError) -> OpError:
        """Build a ``fault`` from a malformed display reply, naming the field.

        A request that fails to type-check is the caller's mistake
        (``invalid_request``); a reply that fails narrowing is an engine-side
        ``fault`` — the display returned what the model cannot recognize. Same
        rendering, different code, so a caller can tell whose fault it was.
        """
        return cls(code="fault", reason=cls.describe(exc.errors()[0]))

    @staticmethod
    def describe(err: ErrorDetails) -> str:
        """Render one Pydantic error as ``<loc>: <msg>`` so the field is named.

        A root-level failure has an empty ``loc`` and reads as the bare message.
        """
        loc = ".".join(str(part) for part in err["loc"])
        return f"{loc}: {err['msg']}" if loc else str(err["msg"])
