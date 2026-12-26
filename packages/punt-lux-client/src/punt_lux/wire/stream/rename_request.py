"""Type a name for a live terminal, and read the daemon's answer."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import ClassVar, Literal, Self

from punt_lux.wire.stream.control_fields import ControlError, ControlFields
from punt_lux.wire.stream.replies import FailureReply, Reply, SuccessReply


@dataclass(frozen=True, slots=True)
class Renamed:
    """The daemon took the request; ``label`` is the name the terminal now shows."""

    label: str = field(repr=False)

    def to_result(self) -> dict[str, object]:
        """Return the body of the success reply that carries this answer."""
        return {"label": self.label}


@dataclass(frozen=True, slots=True)
class RenameRefused:
    """The name was not taken; ``reason`` is text to show the person who typed it."""

    reason: str
    retryable: bool = False


type RenameAnswer = Renamed | RenameRefused


@dataclass(frozen=True, slots=True)
class RenameRequest:
    """Name ``session`` what a person typed; a blank ``label`` clears that name.

    The label is bounded here and judged by the daemon, so a name it will not
    take is answered with a reason and the connection stays up.
    """

    request_id: int
    session: str
    label: str = field(repr=False)  # typed by a person: kept out of logs
    OP: ClassVar[Literal["rename"]] = "rename"
    MAX_SENT: ClassVar[int] = 1024

    def __post_init__(self) -> None:
        self._validate(self.to_dict())

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.request_id,
            "op": self.OP,
            "session": self.session,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Self:
        fields = cls._validate(raw)
        return cls(
            fields.request_id(), fields.session(), fields.text("label", cls.MAX_SENT)
        )

    def answered_by(self, reply: Reply) -> RenameAnswer:
        """Return what ``reply`` says about this request.

        Raises:
            ControlError: ``reply`` answers another request, or is a success
                that names no label.
        """
        if reply.request_id != self.request_id:
            raise ControlError("reply answers another request")
        match reply:
            case FailureReply(error=reason, retryable=retryable):
                return RenameRefused(reason, retryable)
            case SuccessReply(result=result):
                label = ControlFields(result).text("label", self.MAX_SENT)
                if not label:
                    raise ControlError("a renamed terminal must have a label")
                return Renamed(label)

    @classmethod
    def _validate(cls, raw: Mapping[str, object]) -> ControlFields:
        fields = ControlFields(raw)
        fields.shape(cls.OP, frozenset({"id", "op", "session", "label"}))
        fields.request_id()
        fields.session()
        fields.text("label", cls.MAX_SENT)
        return fields
