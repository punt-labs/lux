"""Message protocol package — wire message types and serialization dispatch.

Sub-modules house each family of message types together with their codec
helpers:

- ``scene``: scene replacement (Scene, Clear)
- ``connect_message``: the connection-identity handshake (Connect), Hub
  identity included
- ``lifecycle``: heartbeat and manifest (Ready, Ping, Pong,
  HubManifest, Unknown)
- ``remote_invocation``: handler invocations for remote execution
  (RemoteEventHandlerInvocation)
- ``menu``: display configuration (Menu, RegisterMenu, Theme)
- ``introspect``: request/response pairs (Introspect, ListScenes, Screenshot,
  Query)

The ``registry`` sub-module holds the ``MessageRegistry`` class — the codec
dispatch table that maps wire ``type`` strings to (class, to_dict, from_dict)
triples.  Tests can construct isolated registries; the production registry is
the module-level ``_registry`` instance populated at import time, inside the
internal ``_wiring`` module (below).

This ``__init__`` is the package's public surface: a thin facade re-exporting
every public name. The union assembly (``ClientMessage`` / ``DisplayMessage``
/ ``Message``) lives in ``message_unions`` and the dispatch-registry wiring in
``_wiring``, the two modules that need an edge to every family submodule, so this
facade's own efferent coupling stays flat no matter how many message families the
package grows to (PL-CU-1).
"""

from __future__ import annotations

from punt_lux.wire.model.messages._wiring import (
    PROTOCOL_VERSION,
    AcceptedMessage,
    CallbackMenuMessage,
    ConnectMessage,
    HubManifestMessage,
    IntrospectRequest,
    IntrospectResponse,
    ListScenesRequest,
    ListScenesResponse,
    MenuMessage,
    MessageRegistry,
    ObserverMessage,
    PingMessage,
    PongMessage,
    QueryRequest,
    QueryResponse,
    ReadyMessage,
    RejectedMessage,
    RemoteEventHandlerInvocation,
    SceneMessage,
    ThemeMessage,
    UnknownMessage,
    message_from_dict,
    message_to_dict,
)
from punt_lux.wire.model.messages.message_unions import Message

__all__ = [
    "PROTOCOL_VERSION",
    "AcceptedMessage",
    "CallbackMenuMessage",
    "ConnectMessage",
    "HubManifestMessage",
    "IntrospectRequest",
    "IntrospectResponse",
    "ListScenesRequest",
    "ListScenesResponse",
    "MenuMessage",
    "Message",
    "MessageRegistry",
    "ObserverMessage",
    "PingMessage",
    "PongMessage",
    "QueryRequest",
    "QueryResponse",
    "ReadyMessage",
    "RejectedMessage",
    "RemoteEventHandlerInvocation",
    "SceneMessage",
    "ThemeMessage",
    "UnknownMessage",
    "message_from_dict",
    "message_to_dict",
]
