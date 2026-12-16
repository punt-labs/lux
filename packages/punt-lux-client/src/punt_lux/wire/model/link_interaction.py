"""``LinkClicked`` — the event a clicked markdown link sends to the Hub.

A link whose target the Display cannot open itself (a relative path, an anchor,
any scheme but web and mail) is the agent's to answer, so the click crosses to
the Hub like any other interaction and the element's ``handlers`` — typically a
``publish`` decorator — tell the agent which ``href`` was clicked.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self

from punt_lux.wire.model.event_payload import EventPayload
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.wire_value import WireValue

__all__ = ["LinkClicked"]


@dataclass(frozen=True, slots=True, init=False)
class LinkClicked:
    """A typed link-click event carrying the clicked ``href`` verbatim."""

    scene_id: SceneId
    element_id: ElementId
    owner_id: ClientId
    href: str
    hub_token: str  # the Hub the Display addresses it to; "" off the Display
    kind: ClassVar[Literal["link_clicked"]] = "link_clicked"

    def __new__(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        href: str,
        hub_token: str = "",
    ) -> Self:
        self = object.__new__(cls)
        object.__setattr__(self, "scene_id", scene_id)
        object.__setattr__(self, "element_id", element_id)
        object.__setattr__(self, "owner_id", owner_id)
        object.__setattr__(self, "href", href)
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
        """Build the event from a wire payload; the payload is the href string."""
        return cls(
            scene_id=scene_id,
            element_id=element_id,
            owner_id=owner_id,
            href=WireValue(value, scene_id=scene_id, element_id=element_id).as_str(
                "a link_clicked payload (string href)"
            ),
        )

    def to_wire_value(self) -> object:
        """Return the wire value a link click sends: the href."""
        return self.href

    def to_payload(self) -> Mapping[str, object]:
        """Return the published payload: identity plus the clicked ``href``."""
        return EventPayload.of(self, self.kind).to_mapping(href=self.href)
