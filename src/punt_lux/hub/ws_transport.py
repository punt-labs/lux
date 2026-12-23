"""luxd's ``/ws`` route: resolve who is connecting, then serve their session.

The listen leg's front door. Every connection declares its identity in the same
``X-Lux-Client-*`` headers REST uses, so the two legs of one client resolve to a
single connection id and a callback registered over REST is delivered on this
socket. An unidentified or malformed handshake is refused rather than served an
anonymous session: a listen leg owns a session, and only a named client may.

Serving that session is :class:`~punt_lux.hub.ws_listen.HubListenSession`'s job; this
module only decides who is asking and hands the socket over.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from pydantic import ValidationError
from starlette.websockets import WebSocket

from punt_lux.hub import hub, hub_lifecycle
from punt_lux.hub.client_calls_instance import hub_client_calls
from punt_lux.hub.replicator_instance import hub_callback_router
from punt_lux.hub.ws_listen import HubListenSession
from punt_lux.kernel.connection_identity import ConnectionSeed
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders

if TYPE_CHECKING:
    from fastapi import FastAPI

    from punt_lux.hub.callback_hold import CallbackRouter
    from punt_lux.hub.client_calls import ClientCalls
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.hub import Hub

logger = logging.getLogger(__name__)

__all__ = ["WS_PATH", "HubListenTransport"]

WS_PATH = "/ws"

# A client that declares no identity in its handshake headers is refused: a listen
# leg owns a session, and only a named client may. 1008 is the WebSocket policy code.
_POLICY_VIOLATION = 1008


@final
class HubListenTransport:
    """Mounts ``/ws`` and builds a :class:`HubListenSession` per connection."""

    _hub: Hub
    _lifecycle: ClientLifecycle
    _router: CallbackRouter
    _calls: ClientCalls
    __slots__ = ("_calls", "_hub", "_lifecycle", "_router")

    def __new__(
        cls,
        hub: Hub,
        lifecycle: ClientLifecycle,
        router: CallbackRouter,
        calls: ClientCalls,
    ) -> Self:
        """Bind a WebSocket transport to its session collaborators."""
        self = super().__new__(cls)
        self._hub = hub
        self._lifecycle = lifecycle
        self._router = router
        self._calls = calls
        return self

    @classmethod
    def for_hub(cls) -> Self:
        """Wire the transport over the Hub's process singletons."""
        return cls(hub, hub_lifecycle, hub_callback_router, hub_client_calls)

    def mount(self, app: FastAPI) -> None:
        """Add the ``/ws`` WebSocket route to the parent app."""
        app.add_api_websocket_route(WS_PATH, self._endpoint, name="listen")

    async def _endpoint(self, websocket: WebSocket) -> None:
        """Resolve the client's identity from the handshake, then serve its session.

        The identity rides the ``X-Lux-Client-*`` handshake headers exactly as it
        does on REST, and the connection is derived from the same declaration dict
        (:class:`ConnectionSeed`), so the two legs resolve to one shared id. An
        unidentified or malformed handshake is refused with a policy-violation close
        rather than served an anonymous session.
        """
        declaration = ClientHeaders.declaration_from(websocket)
        identity = self._identity_of(declaration)
        if declaration is None or identity is None:
            await websocket.close(code=_POLICY_VIOLATION)
            return
        conn = ConnectionSeed(declaration).connection_id
        session = HubListenSession(
            websocket,
            conn,
            identity,
            self._hub,
            self._lifecycle,
            self._router,
            self._calls,
            inbox=self._uses_inbox(websocket, identity),
        )
        await session.run()

    @staticmethod
    def _uses_inbox(websocket: WebSocket, identity: ClientIdentity) -> bool:
        """Negotiate a listen leg that leaves topic delivery to MCP."""
        offered = websocket.scope.get("subprotocols", ())
        protocols = {HubListenSession.INBOX, HubListenSession.NOTIFY}
        return identity.kind == "mcp-session" and not protocols.isdisjoint(offered)

    @staticmethod
    def _identity_of(declaration: dict[str, object] | None) -> ClientIdentity | None:
        """Validate a handshake declaration into an identity, or ``None`` if unusable.

        A wire boundary: an unnamed handshake (``declaration`` is ``None``), or one
        whose identity fields are garbled, is refused the leg — the absence is the
        documented outcome, not a raised error that would crash the connection.
        """
        if declaration is None:
            return None
        try:
            return ClientIdentity.model_validate(declaration)
        except ValidationError:
            logger.info("listen handshake declared a malformed identity; refusing")
            return None
