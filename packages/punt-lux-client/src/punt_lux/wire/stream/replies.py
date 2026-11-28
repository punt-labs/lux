"""Success and failure envelopes for channel-zero control requests."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, cast

from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.reply_envelope import ReplyEnvelope

if TYPE_CHECKING:
    from punt_lux.wire.stream.failure_code import FailureCode


@dataclass(frozen=True, slots=True)
class SuccessReply:
    request_id: int
    result: Mapping[str, object]

    def to_dict(self) -> dict[str, object]:
        return {"id": self.request_id, "ok": True, "result": dict(self.result)}

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Self:
        if (
            frozenset(raw) != frozenset({"id", "ok", "result"})
            or raw.get("ok") is not True
        ):
            raise ControlError("invalid success envelope")
        result = raw.get("result")
        if not isinstance(result, dict):
            raise ControlError("reply result must be an object")
        return cls(ReplyEnvelope(raw).request_id(), cast("dict[str, object]", result))


@dataclass(frozen=True, slots=True)
class FailureReply:
    """A refused or failed request: its reason, its category and whether to retry.

    ``retryable`` says the same request may succeed later; ``code`` says whether
    the failed request already took effect.
    """

    request_id: int
    error: str
    code: FailureCode
    retryable: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.request_id,
            "ok": False,
            "error": self.error,
            "code": self.code,
            "retryable": self.retryable,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Self:
        fields = ReplyEnvelope(raw)
        code, retryable = fields.failure()
        return cls(fields.request_id(), fields.text("error", 4096), code, retryable)


type Reply = SuccessReply | FailureReply


class ReplyCodec:
    """Control envelopes contain bounded JSON, never terminal snapshot bytes."""

    @staticmethod
    def encode(reply: Reply) -> bytes:
        return ReplyEnvelope.encode(reply.to_dict())

    @staticmethod
    def decode(data: bytes) -> Reply:
        fields = ReplyEnvelope.decode(data)
        if fields.get("ok") is True:
            return SuccessReply.from_dict(fields)
        return FailureReply.from_dict(fields)
