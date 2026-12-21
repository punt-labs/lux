"""``WikilinkClicked`` — the event a clicked markdown ``[[wikilink]]`` sends to the Hub.

A wikilink names a page, not an address, so only the agent can answer it: the
click crosses to the Hub and the element's ``handlers`` — typically a
``publish`` decorator — tell the agent which ``target`` was clicked.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self

from punt_lux.wire.model.event_payload import EventPayload
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.wire_value import WireValue

__all__ = ["WikilinkClicked"]


@dataclass(frozen=True, slots=True, init=False)
class WikilinkClicked:
    """A typed wikilink-click event carrying the clicked ``target`` verbatim."""

    scene_id: SceneId
    element_id: ElementId
    owner_id: ClientId
    target: str
    hub_token: str  # the Hub the Display addresses it to; "" off the Display
    kind: ClassVar[Literal["wikilink_clicked"]] = "wikilink_clicked"

    def __new__(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        target: str,
        hub_token: str = "",
    ) -> Self:
        self = object.__new__(cls)
        object.__setattr__(self, "scene_id", scene_id)
        object.__setattr__(self, "element_id", element_id)
        object.__setattr__(self, "owner_id", owner_id)
        object.__setattr__(self, "target", target)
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
        """Build the event from a wire payload; the payload is the target string."""
        return cls(
            scene_id=scene_id,
            element_id=element_id,
            owner_id=owner_id,
            target=WireValue(value, scene_id=scene_id, element_id=element_id).as_str(
                "a wikilink_clicked payload (string target)"
            ),
        )

    def to_wire_value(self) -> object:
        """Return the wire value a wikilink click sends: the target."""
        return self.target

    def to_payload(self) -> Mapping[str, object]:
        """Return the published payload: identity plus the clicked ``target``."""
        return EventPayload.of(self, self.kind).to_mapping(target=self.target)
