"""``HeadingClicked`` — the event a click on a markdown heading sends to the Hub.

A click on a heading's title tells the agent which section the user chose, so it
can answer with more of that section. The click crosses to the Hub like any other
interaction; the element's ``handlers`` — typically a ``publish`` decorator —
tell the agent the heading's ``level`` and ``text``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self

from punt_lux.wire.model.event_payload import EventPayload
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.wire_value import WireValue

__all__ = ["HeadingClicked"]


@dataclass(frozen=True, slots=True, init=False)
class HeadingClicked:
    """A typed heading-click event: the heading's level (1 to 6) and its text."""

    scene_id: SceneId
    element_id: ElementId
    owner_id: ClientId
    level: int
    text: str
    hub_token: str  # the Hub the Display addresses it to; "" off the Display
    kind: ClassVar[Literal["heading_clicked"]] = "heading_clicked"

    def __new__(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        level: int,
        text: str,
        hub_token: str = "",
    ) -> Self:
        self = object.__new__(cls)
        object.__setattr__(self, "scene_id", scene_id)
        object.__setattr__(self, "element_id", element_id)
        object.__setattr__(self, "owner_id", owner_id)
        object.__setattr__(self, "level", level)
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "hub_token", hub_token)
        return self

    @classmethod
    def from_wire(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        value: object,
    ) -> Self:
        """Build the event from a wire payload ``{"level": 2, "text": "Usage"}``."""
        payload = WireValue(value, scene_id=scene_id, element_id=element_id).as_mapping(
            "a heading_clicked payload ({level, text})"
        )
        return cls(
            scene_id=scene_id,
            element_id=element_id,
            owner_id=owner_id,
            level=payload.field("level").as_int("a heading level (integer)"),
            text=payload.field("text").as_str("a heading text (string)"),
        )

    def to_wire_value(self) -> object:
        """Return the wire value a heading click sends: its level and text."""
        return {"level": self.level, "text": self.text}

    def to_payload(self) -> Mapping[str, object]:
        """Return the published payload: identity plus the heading's level and text."""
        return EventPayload.of(self, self.kind).to_mapping(
            level=self.level, text=self.text
        )
