"""The launcher wire methods a client composes over its REST transport."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final
from urllib.parse import urlencode

from punt_lux.client.rest_error_body import ErrorBody
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_reply import RestReply
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.launcher_results import LauncherAdded, LauncherList
from punt_lux.wire.operations.menu_results import Ok

if TYPE_CHECKING:
    from pydantic import BaseModel

    from punt_lux.client.rest_transport import HttpTransport
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.launcher_requests import (
        AddLauncherRequest,
        ListLaunchersRequest,
        RemoveLauncherRequest,
    )

__all__ = ["_LauncherRestOps"]


@final
class _LauncherRestOps:
    """Wraps the ``/terminal/launchers`` REST routes."""

    _PATH: ClassVar[str] = "/terminal/launchers"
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

    def add_launcher(
        self, request: AddLauncherRequest | OpError, *, scope: Scope
    ) -> LauncherAdded | OpError:
        """Add a launcher through ``POST /terminal/launchers``."""
        del scope  # REST composes scope from the identity headers on every request
        if isinstance(request, OpError):
            return request
        call = HttpCall.post(self._PATH, request, self._headers)
        return self._answer(call, LauncherAdded)

    def list_launchers(
        self, request: ListLaunchersRequest | OpError, *, scope: Scope
    ) -> LauncherList | OpError:
        """List the launchers through ``GET /terminal/launchers``."""
        del scope
        if isinstance(request, OpError):
            return request
        call = HttpCall.read(self._target(host=request.host), self._headers)
        return self._answer(call, LauncherList)

    def remove_launcher(
        self, request: RemoveLauncherRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Remove a launcher through ``DELETE /terminal/launchers``."""
        del scope
        if isinstance(request, OpError):
            return request
        target = self._target(name=request.name, host=request.host)
        call = HttpCall.delete(target, self._headers)
        return self._answer(call, Ok)

    def _answer[T: BaseModel](self, call: HttpCall, ok: type[T]) -> T | OpError:
        response = self._transport.request(call.waiting(self._PATIENCE_S))
        # A Hub names a code on every refusal; a bare 404 is a route it lacks.
        if response.status == 404 and ErrorBody(response.body).code() is None:
            return OpError(
                code="not_found",
                reason="this Lux Hub is older than the client; "
                "run `lux hub restart` on its host",
            )
        return RestReply(response).read(ok)

    def _target(self, **query: str | None) -> str:
        # A query, not a path segment: a name may hold "/" or be "..".
        given = {key: value for key, value in query.items() if value is not None}
        return f"{self._PATH}?{urlencode(given)}" if given else self._PATH
