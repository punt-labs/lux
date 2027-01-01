"""The wire unions: what the Hub may send a display, what a display may send, both."""

from __future__ import annotations

from punt_lux.wire.model.messages.acceptance import AcceptedMessage, RejectedMessage
from punt_lux.wire.model.messages.connect_message import (
    ConnectMessage,
    MeshRefused,
    MeshRosterMessage,
)
from punt_lux.wire.model.messages.introspect import (
    IntrospectRequest,
    IntrospectResponse,
    ListScenesRequest,
    ListScenesResponse,
    QueryRequest,
    QueryResponse,
)
from punt_lux.wire.model.messages.lifecycle import (
    HubManifestMessage,
    PingMessage,
    PongMessage,
    ReadyMessage,
    UnknownMessage,
)
from punt_lux.wire.model.messages.menu import (
    CallbackMenuMessage,
    MenuMessage,
    ThemeMessage,
)
from punt_lux.wire.model.messages.observer import ObserverMessage
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.messages.scene import SceneMessage

__all__ = ["ClientMessage", "DisplayMessage", "Message"]

ClientMessage = (
    SceneMessage
    | PingMessage
    | IntrospectRequest
    | ListScenesRequest
    | MenuMessage
    | CallbackMenuMessage
    | ThemeMessage
    | ConnectMessage
    | HubManifestMessage
    | QueryRequest
)

DisplayMessage = (
    ReadyMessage
    | MeshRosterMessage
    | MeshRefused
    | AcceptedMessage
    | RejectedMessage
    | RemoteEventHandlerInvocation
    | ObserverMessage
    | PongMessage
    | IntrospectResponse
    | ListScenesResponse
    | QueryResponse
)

Message = ClientMessage | DisplayMessage | UnknownMessage
