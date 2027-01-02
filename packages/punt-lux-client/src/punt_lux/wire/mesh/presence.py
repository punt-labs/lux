"""Bounded Room presence messages for one authenticated source session."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import ClassVar, Literal, Protocol, Self, TypeGuard, final

type PresenceKind = Literal["snapshot", "move", "withdraw"]
_ID = re.compile(r"[a-zA-Z0-9._:-]{1,253}")


def _is_kind(value: object) -> TypeGuard[PresenceKind]:
    return value in ("move", "withdraw", "snapshot")


def _is_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


class PeerGreeting(Protocol):
    """Identify the sender using the link's verified greeting."""

    @property
    def layout_id(self) -> str: ...

    @property
    def instance_id(self) -> str: ...

    @property
    def nonce(self) -> str: ...


@final
@dataclass(frozen=True, slots=True)
class PresenceSession:
    """Scope client lifetimes to a layout, store and fresh connection."""

    layout_id: str
    instance_id: str
    nonce: str

    def __post_init__(self) -> None:
        if not (
            _ID.fullmatch(self.layout_id)
            and _ID.fullmatch(self.instance_id)
            and re.fullmatch("[0-9a-f]{64}", self.nonce)
        ):
            raise ValueError("invalid presence session")

    @classmethod
    def from_hello(cls, hello: PeerGreeting) -> Self:
        """Bind to the verified local or remote side of the link."""
        return cls(hello.layout_id, hello.instance_id, hello.nonce)

    def to_dict(self) -> dict[str, str]:
        """Encode the source binding."""
        return {
            "layout_id": self.layout_id,
            "instance_id": self.instance_id,
            "nonce": self.nonce,
        }

    @classmethod
    def from_dict(cls, raw: object) -> Self:
        """Require all three identifiers without coercion."""
        match raw:
            case {
                "layout_id": str(layout),
                "instance_id": str(store),
                "nonce": str(nonce),
            }:
                return cls(layout, store, nonce)
            case _:
                raise ValueError("invalid presence binding")


@final
@dataclass(frozen=True, slots=True)
class Participant:
    """Report one process lifetime's Room, empty only for withdrawal."""

    lifetime: str
    room_id: str

    def __post_init__(self) -> None:
        if not _ID.fullmatch(self.lifetime) or (
            self.room_id and not _ID.fullmatch(self.room_id)
        ):
            raise ValueError("invalid participant")

    def to_dict(self) -> dict[str, str]:
        """Encode only displayable presence information."""
        return {"lifetime": self.lifetime, "room_id": self.room_id}

    @classmethod
    def from_dict(cls, raw: object) -> Self:
        """Decode a process lifetime and stable Room identifier."""
        match raw:
            case {"lifetime": str(client), "room_id": str(room)}:
                return cls(client, room)
            case _:
                raise ValueError("invalid participant fields")


@final
@dataclass(frozen=True, slots=True)
class PresenceMessage:
    """Carry one change or one zero-based page of a complete snapshot."""

    TYPE: ClassVar[str] = "room.presence"
    PAGE_SIZE: ClassVar[int] = 128
    MAX_PAGES: ClassVar[int] = 16
    session: PresenceSession
    sequence: int
    kind: PresenceKind
    participants: tuple[Participant, ...]
    page: int = 0
    pages: int = 1

    def __post_init__(self) -> None:
        self._check_counters()
        if self.kind == "snapshot":
            self._check_page()
        elif not _is_kind(self.kind) or self.pages != 1 or len(self.participants) != 1:
            raise ValueError("expected a single presence change")
        if any(bool(p.room_id) == (self.kind == "withdraw") for p in self.participants):
            raise ValueError("invalid Room for presence action")

    def _check_counters(self) -> None:
        if any(type(n) is not int for n in (self.sequence, self.page, self.pages)):
            raise ValueError("invalid presence counters")
        if (
            not 0 < self.sequence < 2**63
            or not 0 <= self.page < self.pages <= self.MAX_PAGES
        ):
            raise ValueError("presence counters out of range")

    def _check_page(self) -> None:
        size = len(self.participants)
        if size > self.PAGE_SIZE or (self.pages > 1 and not size):
            raise ValueError("invalid presence page size")
        if self.page + 1 < self.pages and size != self.PAGE_SIZE:
            raise ValueError("short intermediate presence page")
        if len({p.lifetime for p in self.participants}) != size:
            raise ValueError("duplicate participant")

    def to_dict(self) -> dict[str, object]:
        """Emit the complete versioned message."""
        return {
            "type": self.TYPE,
            "version": 1,
            "session": self.session.to_dict(),
            "sequence": self.sequence,
            "kind": self.kind,
            "participants": [p.to_dict() for p in self.participants],
            "page": self.page,
            "pages": self.pages,
        }

    @classmethod
    def _participants(cls, items: object) -> tuple[Participant, ...]:
        if not _is_list(items) or len(items) > cls.PAGE_SIZE:
            raise ValueError("invalid presence page length")
        return tuple(Participant.from_dict(item) for item in items)

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> Self:
        """Reject extra fields, coercion, unknown versions and oversized pages."""
        match raw:
            case {
                "session": session,
                "sequence": int(sequence),
                "kind": kind,
                "version": version,
                "participants": items,
                "page": int(page),
                "pages": int(pages),
            } if type(version) is int and _is_kind(kind):
                result = cls(
                    PresenceSession.from_dict(session),
                    sequence,
                    kind,
                    cls._participants(items),
                    page,
                    pages,
                )
                if raw == result.to_dict():
                    return result
                raise ValueError("unexpected presence fields or version")
            case _:
                raise ValueError("invalid presence message")

    def encode(self) -> bytes:
        """Serialize to the compact JSON payload of one Room frame."""
        return json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":")
        ).encode()

    @classmethod
    def decode(cls, payload: bytes) -> Self:
        """Require the exact wire representation, including unique keys."""
        if len(payload) > 256 * 1024:
            raise ValueError("oversized presence frame")
        try:
            raw = json.loads(payload.decode())
        except RecursionError as exc:
            raise ValueError("nested presence frame") from exc
        result = cls.from_dict(raw)
        if result.encode() != payload:
            raise ValueError("noncanonical presence frame")
        return result
