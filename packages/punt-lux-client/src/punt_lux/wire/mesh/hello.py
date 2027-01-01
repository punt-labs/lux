"""Room peer greeting inside an authenticated TLS connection."""

from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass, field
from typing import ClassVar, Self, cast, final


@final
@dataclass(frozen=True, slots=True)
class RoomHello:
    """A fresh greeting scoped to one layout and ordered pair of stores."""

    TYPE: ClassVar[str] = "room.hello"
    LIMIT: ClassVar[int] = 2048
    layout_id: str
    hostname: str
    instance_id: str
    target: str
    revision: int
    nonce: str = field(default_factory=secrets.token_hex)

    def __post_init__(self) -> None:
        for name in (self.layout_id, self.instance_id, self.target, self.hostname):
            if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,253}", name):
                raise ValueError("invalid Room identity")
        if self.instance_id == self.target or not re.fullmatch(
            "[0-9a-f]{64}", self.nonce
        ):
            raise ValueError("invalid Room session")
        if type(self.revision) is not int or not 0 <= self.revision < 2**63:
            raise ValueError("invalid Room roster revision")

    def to_dict(self) -> dict[str, object]:
        """Return the complete versioned greeting."""
        return {
            "type": self.TYPE,
            "version": 1,
            "layout_id": self.layout_id,
            "hostname": self.hostname,
            "instance_id": self.instance_id,
            "target": self.target,
            "revision": self.revision,
            "nonce": self.nonce,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> Self:
        """Reject incompatible versions, unexpected fields and type coercion."""

        def text(key: str) -> str:
            value = data.get(key)
            if not isinstance(value, str):
                raise ValueError("missing Room hello field")
            return value

        revision = data.get("revision")
        if type(data.get("version")) is not int or type(revision) is not int:
            raise ValueError("invalid Room hello version or revision")
        result = cls(
            text("layout_id"),
            text("hostname"),
            text("instance_id"),
            text("target"),
            revision,
            text("nonce"),
        )
        if data != result.to_dict():
            raise ValueError("incompatible Room hello")
        return result

    def encode(self) -> bytes:
        """Emit sorted, compact UTF-8 JSON."""
        return json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":")
        ).encode()

    @classmethod
    def decode(cls, payload: bytes) -> Self:
        """Require the exact encoding, including unique keys."""
        if len(payload) > cls.LIMIT:
            raise ValueError("oversized Room hello")
        try:
            data = json.loads(payload.decode())
        except RecursionError as exc:
            raise ValueError("nested Room hello") from exc
        if not isinstance(data, dict):
            raise ValueError("expected Room hello object")
        result = cls.from_dict(cast("dict[str, object]", data))
        if result.encode() != payload:
            raise ValueError("noncanonical Room hello")
        return result
