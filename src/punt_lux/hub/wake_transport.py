"""luxd's ``/wake`` route: the notice connection of one Claude Code process."""

from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING, ClassVar, Self, final

from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocketDisconnect

from punt_lux.hub import hub_lifecycle
from punt_lux.hub.inbox_registry import registry
from punt_lux.hub.wake_channel import WakeChannel
from punt_lux.hub.wake_lease import WakeLease
from punt_lux.hub.wake_pairing import WakePairing
from punt_lux.kernel.claude_process import ClaudeProcess
from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.peer_text import PeerText
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.scope import Scope

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi import FastAPI
    from starlette.websockets import WebSocket

    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.inbox_registry import InboxRegistry

__all__ = ["WAKE_PATH", "WakeTransport"]

logger = logging.getLogger(__name__)

WAKE_PATH = "/wake"

_POLICY_VIOLATION = 1008
_INTERNAL_ERROR = 1011
# The subprotocol an MCP WebSocket client offers, mcp-proxy among them.
_SUBPROTOCOL = "mcp"


@final
class WakeTransport:
    """Mounts ``/wake`` and serves one channel per connection."""

    # Far inside every lease length a session holds.
    RENEW_SECONDS: ClassVar[float] = 15.0

    _lifecycle: ClientLifecycle
    _inboxes: InboxRegistry
    _renew_every: float
    _has_tools: Callable[[str], bool]
    __slots__ = ("_has_tools", "_inboxes", "_lifecycle", "_renew_every")

    def __new__(
        cls,
        lifecycle: ClientLifecycle,
        inboxes: InboxRegistry,
        renew_every: float,
        has_tools: Callable[[str], bool],
    ) -> Self:
        """Bind the route to the sessions it keeps and the inboxes it watches."""
        self = super().__new__(cls)
        self._lifecycle = lifecycle
        self._inboxes = inboxes
        self._renew_every = renew_every
        self._has_tools = has_tools
        return self

    @classmethod
    def for_hub(cls, has_tools: Callable[[str], bool]) -> Self:
        """Wire the transport over the Hub's singletons and its tool sessions."""
        return cls(hub_lifecycle, registry, cls.RENEW_SECONDS, has_tools)

    def mount(self, app: FastAPI) -> None:
        """Add the ``/wake`` WebSocket route to the parent app."""
        app.router.routes.append(WebSocketRoute(WAKE_PATH, self._endpoint, name="wake"))

    async def _endpoint(self, websocket: WebSocket) -> None:
        """Serve a notice connection that names a well-formed process."""
        declared = websocket.query_params.get(ClaudeProcess.PARAMETER, "")
        try:
            connection = ClaudeProcess(declared).connection_id
        except ValueError:
            logger.warning(
                "refusing a wake connection with a malformed process value: %s",
                PeerText(declared).logged(),
            )
            await websocket.close(code=_POLICY_VIOLATION)
            return
        offered = websocket.scope.get("subprotocols", ())
        await websocket.accept(
            subprotocol=_SUBPROTOCOL if _SUBPROTOCOL in offered else None
        )
        scope = Scope.observed(connection, ClientHost.of_connection(websocket))
        channel = WakeChannel(websocket, connection, self._inboxes)
        pairing = WakePairing(connection, self._has_tools)
        lease = WakeLease(self._lifecycle, scope, self._renew_every, pairing.check)
        logger.info("wake connected for %s", connection)
        try:
            await lease.hold(channel.run())
        except ProgrammerError:
            raise
        except Exception:
            # The proxy dials again when the socket closes, which starts a
            # fresh renewal; left open, the session would lapse unnoticed.
            logger.exception("wake connection failed; closing it")
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await websocket.close(code=_INTERNAL_ERROR)
