"""ASGI guard that refuses a foreign Host or browser Origin on luxd's routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from starlette.responses import PlainTextResponse

from punt_lux.hub.refusal_log import RefusalLog

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send

    from punt_lux.hub.transport_policy import LoopbackTransportPolicy

__all__ = ["LoopbackGuard"]

_WS_POLICY_VIOLATION = 1008


@final
class LoopbackGuard:
    """Refuse requests whose Host, or whose WebSocket Origin, is not loopback.

    A page that rebinds its DNS name to 127.0.0.1 is same-origin after the
    rebind, so CORS does not stop it from sending requests. Checking Host
    refuses every REST call and WebSocket upgrade from such a page; checking
    Origin on the upgrade refuses a cross-site page that sends a loopback Host.
    Clients that are not browsers send no Origin and pass. A repeated Host or
    Origin header is refused: Starlette and the MCP SDK read the first copy, so
    no single copy can be judged on behalf of the request.

    A refused REST request gets HTTP 421; a refused ``/ws`` upgrade is closed before
    it is accepted, which a client sees as an HTTP 403 handshake denial. This
    protects against DNS rebinding from a web page, not against other local
    processes, which stay trusted on the loopback interface.
    """

    _app: ASGIApp
    _policy: LoopbackTransportPolicy
    _log: RefusalLog
    __slots__ = ("_app", "_log", "_policy")

    def __new__(cls, app: ASGIApp, policy: LoopbackTransportPolicy) -> Self:
        """Wrap ``app`` with the loopback rule owned by ``policy``."""
        self = super().__new__(cls)
        self._app = app
        self._policy = policy
        self._log = RefusalLog()
        return self

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve the request unless its Host or Origin is refused."""
        kind = scope["type"]
        if kind not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        path = scope.get("path", "")
        hosts = self._copies(scope, b"host")
        if len(hosts) != 1 or not self._policy.allows_host_header(hosts[0]):
            self._log.refuse("Host", ", ".join(hosts), kind, path)
            await self._refuse(scope, receive, send)
            return
        origins = self._copies(scope, b"origin")
        if kind == "websocket" and origins and not self._allows_origins(origins):
            self._log.refuse("Origin", ", ".join(origins), kind, path)
            await self._refuse(scope, receive, send)
            return
        await self._app(scope, receive, send)

    def _allows_origins(self, origins: list[str]) -> bool:
        return len(origins) == 1 and self._policy.allows_origin_header(origins[0])

    @staticmethod
    def _copies(scope: Scope, name: bytes) -> list[str]:
        return [v.decode("latin-1") for k, v in scope["headers"] if k == name]

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": _WS_POLICY_VIOLATION})
            return
        await PlainTextResponse("forbidden host", status_code=421)(scope, receive, send)
