"""ASGI guard that refuses a foreign Host or browser Origin on luxd's routes."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from starlette.responses import PlainTextResponse

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send

    from punt_lux.hub.transport_policy import LoopbackTransportPolicy

__all__ = ["LoopbackGuard"]

logger = logging.getLogger(__name__)

_WS_POLICY_VIOLATION = 1008


@final
class LoopbackGuard:
    """Refuse requests whose Host, or whose WebSocket Origin, is not loopback.

    A page that rebinds its DNS name to 127.0.0.1 is same-origin after the
    rebind, so CORS does not stop it from sending requests. Checking Host
    refuses every REST call and WebSocket upgrade from such a page; checking
    Origin on the upgrade refuses a cross-site page that sends a loopback Host.
    Clients that are not browsers send no Origin and pass.
    """

    _app: ASGIApp
    _policy: LoopbackTransportPolicy
    __slots__ = ("_app", "_policy")

    def __new__(cls, app: ASGIApp, policy: LoopbackTransportPolicy) -> Self:
        """Wrap ``app`` with the loopback rule owned by ``policy``."""
        self = super().__new__(cls)
        self._app = app
        self._policy = policy
        return self

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve the request unless its Host or Origin is refused."""
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        headers = {
            k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]
        }
        host = headers.get("host", "")
        if not self._policy.allows_host_header(host):
            logger.warning("refused request with non-loopback Host %r", host)
            await self._refuse(scope, receive, send, 421)
            return
        origin = headers.get("origin")
        if (
            scope["type"] == "websocket"
            and origin is not None
            and not self._policy.allows_origin_header(origin)
        ):
            logger.warning(
                "refused WebSocket upgrade with non-loopback Origin %r", origin
            )
            await self._refuse(scope, receive, send, 403)
            return
        await self._app(scope, receive, send)

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send, status: int) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": _WS_POLICY_VIOLATION})
            return
        await PlainTextResponse("forbidden host", status_code=status)(
            scope, receive, send
        )
