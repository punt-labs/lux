"""The typed wire frames of the persistent WebSocket listen leg.

A persistent client — a daemon holding one connection to luxd — speaks these
frames over the WebSocket. They are pydantic models discriminated by a ``kind``
tag, so a frame parses into exactly one shape and never a raw dict. The client
sends :class:`SubscribeFrame` and :class:`RenewFrame`; the Hub sends
:class:`ReadyFrame` on connect, :class:`EventFrame` for a subscribed topic's
publish, :class:`CallbackFrame` for a menu click routed to this session, and
:class:`RequestFrame` for a typed request the client is asked to answer; the
client answers with :class:`ReplyFrame` or :class:`RefusalFrame`.

Both ends share this module, so the client's send is the server's read and back:
:data:`ClientFrames` parses what the Hub receives, :data:`ServerFrames` parses
what the client receives, and each frame serializes itself with
``model_dump_json``.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    SerializerFunctionWrapHandler,
    TypeAdapter,
)
from pydantic_core import core_schema

from punt_lux.wire.model.messages.end_notices import AckEndFrame, OwedEnd
from punt_lux.wire.model.messages.inbox_checkpoint import InboxCheckpoint
from punt_lux.wire.model.messages.inbox_frame import InboxFrame
from punt_lux.wire.model.messages.kept_frame import KeptFrame
from punt_lux.wire.model.messages.relay_frames import (
    RefusalFrame,
    ReplyFrame,
    RequestFrame,
)
from punt_lux.wire.model.messages.scene_notice import SceneNotice, SceneRemoved

__all__ = [
    "CallbackFrame",
    "ClientFrame",
    "ClientFrames",
    "EventFrame",
    "ReadyFrame",
    "RenewFrame",
    "ServerFrame",
    "ServerFrames",
    "SubscribeFrame",
]


class SubscribeFrame(BaseModel):
    """Ask the Hub to subscribe this connection to each named topic."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["subscribe"] = "subscribe"
    topics: tuple[str, ...]


class RenewFrame(BaseModel):
    """Keep the lease alive, optionally requesting a notice revision boundary."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["renew"] = "renew"
    checkpoint: int | None = Field(
        default=None,
        strict=True,
        ge=1,
        le=9007199254740991,
    )

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[BaseModel], handler: GetCoreSchemaHandler, /
    ) -> core_schema.CoreSchema:
        # A wrap serializer without a return schema keeps the named model fields
        # in OpenAPI. Field(exclude_if=...) only works from Pydantic 2.12.
        schema = handler(source)
        if schema["type"] != "model":
            raise TypeError("RenewFrame requires a Pydantic model schema")
        serializer = core_schema.wrap_serializer_function_ser_schema(cls._serialize)
        return {**schema, "serialization": serializer}

    def _serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        fields: dict[str, object] = handler(self)
        if self.checkpoint is None:
            fields.pop("checkpoint", None)
        return fields


# What the Hub receives from a persistent client, parsed to one shape by ``kind``.
ClientFrame = Annotated[
    SubscribeFrame | RenewFrame | ReplyFrame | RefusalFrame | AckEndFrame,
    Field(discriminator="kind"),
]
ClientFrames: TypeAdapter[
    SubscribeFrame | RenewFrame | ReplyFrame | RefusalFrame | AckEndFrame
] = TypeAdapter(ClientFrame)


class ReadyFrame(BaseModel):
    """The handshake acknowledgement: the connection id the Hub bound this client to.

    The client reads it back to confirm the identity it declared resolved to the
    connection its REST-registered callbacks are held under — the two legs' shared
    key (see :class:`punt_lux.kernel.connection_identity.ConnectionSeed`).
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["ready"] = "ready"
    connection_id: str
    files_session: str = Field(
        default="", repr=False, exclude_if=lambda value: not value
    )
    # Every end the Hub still owes this owner, listed until it acknowledges each.
    owed_ends: tuple[OwedEnd, ...] = ()
    # Every frame the Hub still holds for this owner; the owner adopts them before
    # it restores anything. Optional, so an older Hub's handshake still parses.
    kept_frames: tuple[KeptFrame, ...] = ()


class EventFrame(BaseModel):
    """A pub-sub event delivered because this connection subscribed to ``topic``."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["event"] = "event"
    topic: str
    # An open-ended agent payload; the wire boundary keeps it ``object``-valued
    # (PY-TS-14) rather than laundering an unknown schema as ``Any``.
    payload: dict[str, object]


class CallbackFrame(BaseModel):
    """A menu click routed to this session: the id of the callback that fired."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["callback"] = "callback"
    callback_id: str
    launch: str = Field(default="", repr=False, exclude_if=lambda value: not value)


# What a persistent client receives from the Hub, parsed to one shape by ``kind``.
ServerFrame = Annotated[
    ReadyFrame
    | SceneNotice
    | SceneRemoved
    | EventFrame
    | CallbackFrame
    | RequestFrame
    | InboxFrame
    | InboxCheckpoint,
    Field(discriminator="kind"),
]
ServerFrames: TypeAdapter[
    ReadyFrame
    | SceneNotice
    | SceneRemoved
    | EventFrame
    | CallbackFrame
    | RequestFrame
    | InboxFrame
    | InboxCheckpoint
] = TypeAdapter(ServerFrame)
