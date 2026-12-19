"""RestReply — read one HTTP response into a typed result or a mapped OpError.

The client sends a request and gets back a status and bytes; turning those into
the operation's success model or an :class:`OpError` is a job of its own, so it
lives here rather than in the client's send path. RestReply owns the inverse of
the REST error table and the one subtlety the client should not carry: a 2xx whose
body is not the expected model is a fault — a stale ephemeral port answered by a
foreign server — not a success.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self, cast, final, get_args

from pydantic import BaseModel, ValidationError

from punt_lux.client.rest_error_body import ErrorBody
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.common import OpErrorCode

if TYPE_CHECKING:
    from punt_lux.client.rest_transport import HttpResponse

__all__ = ["RestReply"]

# The inverse of the REST error table (rest/status.py maps code -> status), read
# from the client's end; an unmapped status is a fault.
_CODE_BY_STATUS: dict[int, OpErrorCode] = {
    401: "identification_required",
    403: "push_required",
    404: "not_found",
    409: "rejected",
    422: "invalid_request",
    502: "fault",
    503: "display_unavailable",
    504: "timeout",
}

# Every code this client knows; a code outside it is a newer Hub's.
_KNOWN_CODES: frozenset[str] = frozenset(get_args(OpErrorCode))


@final
class RestReply:
    """One HTTP response from luxd, read as the expected model or a mapped error."""

    _response: HttpResponse
    __slots__ = ("_response",)

    def __new__(cls, response: HttpResponse) -> Self:
        """Wrap an HTTP response for typed result decoding."""
        self = super().__new__(cls)
        self._response = response
        return self

    def read[T: BaseModel](self, ok: type[T]) -> T | OpError:
        """Return the reply parsed as ``ok``, or the mapped ``OpError``.

        A 2xx whose body is not ``ok`` is defended like the error path — not with a
        traceback — and its reason names a short body preview so a wrong server on a
        stale port is recognizable rather than guessed at.
        """
        response = self._response
        if 200 <= response.status < 300:
            try:
                return ok.model_validate_json(response.body)
            except ValidationError:
                snippet = ErrorBody(response.body).snippet()
                tail = f": {snippet}" if snippet else ""
                return OpError(
                    code="fault",
                    reason=f"luxd returned an unexpected {response.status} body{tail}",
                )
        return self._refusal()

    def read_json(self) -> dict[str, object] | OpError:
        """Return the reply's JSON object, or the mapped ``OpError``.

        For a caller that decodes the body into its own model; a 2xx body that is
        not a JSON object is a fault, as in :meth:`read`.
        """
        response = self._response
        if not 200 <= response.status < 300:
            return self._refusal()
        try:
            body = json.loads(response.body)
        except ValueError:
            body = None
        if isinstance(body, dict):
            return cast("dict[str, object]", body)
        return OpError(
            code="fault",
            reason=f"luxd returned an unexpected {response.status} body",
        )

    def _refusal(self) -> OpError:
        """Map a non-2xx response to its ``OpError``."""
        response = self._response
        body = ErrorBody(response.body)
        return OpError(
            code=self._code_of(body, response.status),
            reason=body.reason(response.status),
            retryable=body.retryable(),
        )

    @staticmethod
    def _code_of(body: ErrorBody, status: int) -> OpErrorCode:
        """Return the code the body names, else the one the status implies.

        Several codes share a status, so a body that names its code is read first;
        a code this client does not know (a newer Hub's) falls back to the status.
        """
        named = body.code()
        if named is not None and named in _KNOWN_CODES:
            return cast("OpErrorCode", named)
        return _CODE_BY_STATUS.get(status, "fault")
