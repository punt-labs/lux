"""One read is a sequence of bounded, individually authorized RPCs."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from hashlib import sha256
from typing import Protocol, Self, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from punt_lux.operations.peer_reads.budget import MAX_REPLY

CHUNK = 64 * 1024


class Greeting(Protocol):
    """Identity fields from a verified Room hello."""

    @property
    def layout_id(self) -> str:
        """Return the negotiated layout."""
        ...

    @property
    def instance_id(self) -> str:
        """Return the authenticated store."""
        ...


@runtime_checkable
class Session(Protocol):
    """The subset of RoomSession required by the frame handler."""

    @property
    def hello(self) -> Greeting:
        """Return the remote greeting."""
        ...

    @property
    def local_hello(self) -> Greeting:
        """Return the local greeting."""
        ...

    @property
    def session_id(self) -> str:
        """Return the pair of fresh nonces."""
        ...

    def current(self) -> bool:
        """Recheck consent, credentials and connection lifetime."""
        ...


@runtime_checkable
class Channel(Protocol):
    """A worker-thread RPC port pinned to one authenticated session."""

    @property
    def session(self) -> Session:
        """Return the exact link used to exchange bytes."""
        ...

    def request(self, payload: bytes, *, current: Callable[[], bool]) -> bytes:
        """Exchange one page or raise OSError on timeout, busy or disconnect."""
        ...


class Ticket(BaseModel):
    """A caller's immutable visit and selection, vouched for by its Hub."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    layout: str = Field(min_length=1, max_length=253)
    room: str = Field(min_length=1, max_length=253)
    caller: str = Field(min_length=1, max_length=253)
    revision: str = Field(min_length=1, max_length=253)
    session: str = Field(pattern="^[0-9a-f]{128}$")
    request_id: str = Field(pattern="^[0-9a-f]{32}$")
    frame: str = Field(pattern="^(f-[0-9a-f]{32})?$")

    def valid(self, link: Session) -> bool:
        """Reject another layout or a retired/replaced link before lookup."""
        return (
            self.layout == link.hello.layout_id == link.local_hello.layout_id
            and self.session == link.session_id
            and link.current()
        )


class Request(BaseModel):
    """A page cursor. The empty version is legal only at offset zero."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    ticket: Ticket
    offset: int = Field(default=0, ge=0, lt=MAX_REPLY, multiple_of=CHUNK)
    version: str = Field(default="", pattern="^([0-9a-f]{64})?$")

    @classmethod
    def decode(cls, payload: bytes, link: Session) -> Self:
        """Require an exact encoding, including unique keys."""
        if len(payload) > 8192:
            raise ValueError("oversized frame request")
        request = cls.model_validate_json(payload)
        if (
            request.model_dump_json().encode() != payload
            or bool(request.offset) != bool(request.version)
            or not request.ticket.valid(link)
        ):
            raise ValueError("invalid frame request")
        return request

    def release(self, data: bytes, revision: str) -> bytes:
        """Bind all chunks to one output placement, request and public value."""
        if self.offset >= len(data):
            return b""
        if len(data) > MAX_REPLY:
            raise ValueError("frame reply outside budget")
        digest = sha256(self.ticket.model_dump_json().encode())
        digest.update(sha256(revision.encode()).digest())
        digest.update(data)
        version = digest.hexdigest()
        if self.version and self.version != version:
            return b""
        return (
            bytes.fromhex(self.ticket.request_id)
            + digest.digest()
            + len(data).to_bytes(4)
            + self.offset.to_bytes(4)
            + data[self.offset : self.offset + CHUNK]
        )

    def accept(self, reply: bytes, total: int) -> tuple[str, int, bytes]:
        """Verify correlation, version, total, alignment and positive progress."""
        version = reply[16:48].hex()
        size = int.from_bytes(reply[48:52])
        offset = int.from_bytes(reply[52:56])
        if (
            reply[:16].hex() != self.ticket.request_id
            or (self.version and version != self.version)
            or (total and total != size)
            or offset != self.offset
            or not offset < size <= MAX_REPLY
            or len(reply) != 56 + min(CHUNK, size - offset)
        ):
            raise ValueError("invalid frame page")
        return version, size, reply[56:]


class Seat(BaseModel):
    """Trusted placement at the reader, including known invalidation epochs."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    layout: str
    room: str
    caller: str
    revision: str

    def start(self, channel: Channel, frame: str) -> Request:
        """Issue a fresh read ID even for a retry on the same session."""
        ticket = Ticket(
            layout=self.layout,
            room=self.room,
            caller=self.caller,
            revision=self.revision,
            session=channel.session.session_id,
            request_id=secrets.token_hex(16),
            frame=frame,
        )
        return Request(ticket=ticket)
