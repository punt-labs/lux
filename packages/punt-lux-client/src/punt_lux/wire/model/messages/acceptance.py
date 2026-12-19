"""AcceptedMessage and RejectedMessage -- the Display's answer to a numbered frame."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Self, cast, final, get_args

__all__ = ["AcceptedMessage", "RejectReason", "RejectedMessage"]

_Register = Callable[
    [str, type, Callable[..., dict[str, Any]], Callable[[dict[str, Any]], Any]],
    None,
]

RejectReason = Literal["too_large", "undecodable", "protocol_version", "out_of_order"]


@final
@dataclass(frozen=True, slots=True)
class AcceptedMessage:
    """The Display read, decoded and queued the frame numbered ``seq``.

    It says nothing about install or paint: the Hub learns nothing about
    presentation from it.
    """

    seq: int
    type: Literal["accepted"] = "accepted"

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the wire dict."""
        return {"type": self.type, "seq": self.seq}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Self:
        """Rebuild from a wire dict; raise on a missing or non-integer ``seq``."""
        return cls(seq=_require_seq(d, "AcceptedMessage"))


@final
@dataclass(frozen=True, slots=True)
class RejectedMessage:
    """The Display could not take the frame numbered ``seq``, for ``reason``."""

    seq: int
    reason: RejectReason
    type: Literal["rejected"] = "rejected"

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the wire dict."""
        return {"type": self.type, "seq": self.seq, "reason": self.reason}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Self:
        """Rebuild from a wire dict; raise on a missing field or an unknown reason."""
        reason = d.get("reason")
        if reason not in get_args(RejectReason):
            err = f"RejectedMessage has an unknown reason: {reason!r}"
            raise ValueError(err)
        return cls(
            seq=_require_seq(d, "RejectedMessage"),
            reason=cast("RejectReason", reason),
        )


def _require_seq(d: dict[str, Any], owner: str) -> int:
    seq = d.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int):
        err = f"{owner} missing or invalid 'seq' field: {seq!r}"
        raise ValueError(err)
    return seq


def register_codecs(register: _Register) -> None:
    """Register the acceptance codecs into a MessageRegistry."""
    register(
        "accepted", AcceptedMessage, AcceptedMessage.to_dict, AcceptedMessage.from_dict
    )
    register(
        "rejected", RejectedMessage, RejectedMessage.to_dict, RejectedMessage.from_dict
    )
