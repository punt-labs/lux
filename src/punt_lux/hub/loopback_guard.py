"""ASGI guard that refuses a foreign Host or browser Origin on luxd's routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from starlette.responses import PlainTextResponse

from punt_lux.hub.refusal_log import RefusalLog

if TYPE_CHECKING:
    from collections.abc import Callable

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
    Origin on every request refuses a cross-site page that sends a loopback
    Host, including a state-changing request that needs no preflight. Clients
    that are not browsers send no Origin and pass. A repeated Host or
    Origin header is refused: Starlette and the MCP SDK read the first copy, so
    no single copy can be judged on behalf of the request.

    A REST request with a refused Host gets HTTP 421 and with a refused Origin
    HTTP 403; a refused ``/ws`` upgrade is closed before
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
        if fault := self._host_fault(hosts):
            self._log.refuse(fault, ", ".join(hosts), kind, path)
            await self._refuse(scope, receive, send, 421)
            return
        origins = self._copies(scope, b"origin")
        if fault := self._origin_fault(origins):
            self._log.refuse(fault, ", ".join(origins), kind, path)
            await self._refuse(scope, receive, send, 403)
            return
        await self._app(scope, receive, send)

    def _host_fault(self, hosts: list[str]) -> str:
        if not hosts:
            return "missing Host"
        return self._fault("Host", hosts, self._policy.allows_host_header)

    def _origin_fault(self, origins: list[str]) -> str:
        if not origins:
            return ""
        return self._fault("Origin", origins, self._policy.allows_origin_header)

    @staticmethod
    def _fault(name: str, copies: list[str], allows: Callable[[str], bool]) -> str:
        """Return why ``copies`` of header ``name`` are refused, or ``""``."""
        if len(copies) > 1:
            return f"repeated {name}"
        return "" if allows(copies[0]) else f"non-loopback {name}"

    @staticmethod
    def _copies(scope: Scope, name: bytes) -> list[str]:
        return [v.decode("latin-1") for k, v in scope["headers"] if k == name]

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send, status: int) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": _WS_POLICY_VIOLATION})
            return
        await PlainTextResponse("forbidden", status_code=status)(scope, receive, send)
