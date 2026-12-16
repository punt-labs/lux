"""Typed open/close event for elements that show expandable nodes.

A toggle of a branch raises ``NodeToggled`` down the same remote-dispatch path as
``ButtonClicked``: the Hub records the node's new open state, as it does for a
collapsing header (DES-046). Any wire-declared ``publish`` handler hands it to the
agent, so an agent hears "the user opened this folder".

It names a node by its stable id, so any element that lists nodes (a file
browser, an outline) can raise it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self

from punt_lux.wire.model.event_payload import EventPayload
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.wire_value import WireValue

__all__ = ["NodeToggled"]


@dataclass(frozen=True, slots=True, init=False)
class NodeToggled:
    """A typed open/close event for one branch of a node tree.

    Carries the branch's stable ``node_id`` and the ``open`` state the user's
    toggle produced. The Hub mirrors it onto the authoritative node and re-pushes;
    an agent that declares a ``publish`` handler hears each toggle, which is how
    "the user opened this folder" reaches it.
    """

    scene_id: SceneId
    element_id: ElementId
    owner_id: ClientId
    node_id: str
    open: bool
    hub_token: str  # the Hub the Display addresses it to; "" off the Display
    kind: ClassVar[Literal["node_toggled"]] = "node_toggled"

    def __new__(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        node_id: str,
        open_: bool,
        hub_token: str = "",
    ) -> Self:
        # ``open_`` avoids shadowing the builtin at the parameter; the attribute
        # stays ``open`` to match the wire key.
        self = object.__new__(cls)
        object.__setattr__(self, "scene_id", scene_id)
        object.__setattr__(self, "element_id", element_id)
        object.__setattr__(self, "owner_id", owner_id)
        object.__setattr__(self, "node_id", node_id)
        object.__setattr__(self, "open", open_)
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
        """Build the toggle event; the payload is ``{"node_id": str, "open": bool}``."""
        payload = WireValue(value, scene_id=scene_id, element_id=element_id).as_mapping(
            "a node_toggled payload (mapping)"
        )
        return cls(
            scene_id=scene_id,
            element_id=element_id,
            owner_id=owner_id,
            node_id=payload.field("node_id").as_str("node_id as a string"),
            open_=payload.field("open").as_bool("open as a bool"),
        )

    def to_wire_value(self) -> object:
        """Return the wire value a toggle sends: the node id and its new state."""
        return {"node_id": self.node_id, "open": self.open}

    def to_payload(self) -> Mapping[str, object]:
        """Return the published payload: identity, the ``node_id`` and its ``open``."""
        return EventPayload.of(self, self.kind).to_mapping(
            node_id=self.node_id, open=self.open
        )
