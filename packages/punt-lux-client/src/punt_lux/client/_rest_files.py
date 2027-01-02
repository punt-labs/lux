"""The Files wire method a client composes over its REST transport."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.client.rest_error_body import ErrorBody
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_reply import RestReply
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.files_results import (
    FilesCheckouts,
    FilesOpened,
    FilesScenes,
)

if TYPE_CHECKING:
    from punt_lux.client.rest_transport import HttpTransport
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.files_requests import OpenFilesRequest

__all__ = ["_FilesRestOps"]


@final
class _FilesRestOps:
    """Wraps the ``/files/open`` REST route."""

    # Longer than the Hub's 15 s wait on a relayed call, so its reason arrives.
    _PATIENCE_S: ClassVar[float] = 20.0

    _transport: HttpTransport
    _headers: dict[str, str]
    __slots__ = ("_headers", "_transport")

    def __new__(cls, transport: HttpTransport, headers: dict[str, str]) -> Self:
        self = super().__new__(cls)
        self._transport = transport
        self._headers = headers
        return self

    def scenes(self) -> FilesScenes | OpError:
        """Read the registered provider's live scene IDs."""
        call = HttpCall.read("/files/scenes", self._headers)
        return RestReply(self._transport.request(call)).read(FilesScenes)

    def checkouts(self) -> FilesCheckouts | OpError:
        """Read only the approved roots needed for the menu."""
        call = HttpCall.read("/files/checkouts", self._headers)
        return RestReply(self._transport.request(call)).read(FilesCheckouts)

    def open_files(
        self, request: OpenFilesRequest | OpError, *, scope: Scope
    ) -> FilesOpened | OpError:
        """Open a path through ``POST /files/open``."""
        del scope  # REST composes scope from the identity headers on every request
        if isinstance(request, OpError):
            return request
        call = HttpCall.post("/files/open", request, self._headers)
        response = self._transport.request(call.waiting(self._PATIENCE_S))
        # A Hub names a code on every refusal; a bare 404 is a route it lacks.
        if response.status == 404 and ErrorBody(response.body).code() is None:
            return OpError(
                code="not_found",
                reason="this Lux Hub is older than the client; "
                "run `lux hub restart` on its host",
            )
        return RestReply(response).read(FilesOpened)
