"""The reserved ``lux.frame`` event that tells an agent its window was closed."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Self, final

from punt_lux.wire.model.messages.end_notices import OwedEnd
from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["FrameClosed"]


@final
@dataclass(frozen=True, slots=True)
class FrameClosed:
    """An owed end as it travels through a session's inbox.

    It names the showing that ended, by the agent's own frame name and that
    showing's generation, so a reader can tell whether the end is still owed: a
    notice for a frame shown again since describes nothing the agent holds.
    """

    TOPIC: ClassVar[str] = "lux.frame"

    end: OwedEnd

    @classmethod
    def reads(cls, message: ObserverMessage) -> bool:
        """Return whether ``message`` is one of these notices."""
        return message.topic == cls.TOPIC

    @classmethod
    def from_message(cls, message: ObserverMessage) -> Self:
        """Read back the end a notice carries."""
        payload = message.payload
        return cls(
            OwedEnd.model_validate(
                {
                    "frame_id": payload["frame_id"],
                    "generation": payload["generation"],
                }
            )
        )

    def observer_message(self) -> ObserverMessage:
        """Render as the event ``recv()`` returns."""
        return ObserverMessage(
            topic=self.TOPIC,
            payload={
                "frame_id": self.end.frame_id,
                "event": "closed",
                "generation": self.end.generation.model_dump(),
            },
        )
