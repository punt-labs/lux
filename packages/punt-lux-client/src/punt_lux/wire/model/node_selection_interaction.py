"""Typed node-click event for elements that show addressable nodes.

A click on a node raises ``NodeSelected`` down the same remote-dispatch path as
``ButtonClicked``: the Hub records the node on the authoritative selection, and
any wire-declared ``publish`` handler hands it to the agent ("the user picked
this node").

It names a node by its stable id, so any element that lists nodes (a file
browser, an outline) can raise it. Kept apart from ``selection_interaction``,
which holds the table's row-set event.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self

from punt_lux.wire.model.event_payload import EventPayload
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.wire_value import WireValue

__all__ = ["NodeSelected"]


@dataclass(frozen=True, slots=True, init=False)
class NodeSelected:
    """A typed node-click event for any element that shows addressable nodes.

    Carries the clicked node's stable ``node_id`` (never a positional index,
    DES-045). One click is one event: the Hub mirrors it onto the authoritative
    selection and any wire-declared ``publish`` handler hands the id to the
    agent. A tree raises it today; a file browser or any other node list raises
    the same event through the same ``RemoteDispatchSpec``.
    """

    scene_id: SceneId
    element_id: ElementId
    owner_id: ClientId
    node_id: str
    hub_token: str  # the Hub the Display addresses it to; "" off the Display
    kind: ClassVar[Literal["node_selected"]] = "node_selected"

    def __new__(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        node_id: str,
        hub_token: str = "",
    ) -> Self:
        self = object.__new__(cls)
        object.__setattr__(self, "scene_id", scene_id)
        object.__setattr__(self, "element_id", element_id)
        object.__setattr__(self, "owner_id", owner_id)
        object.__setattr__(self, "node_id", node_id)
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
        """Build the node-click event; the payload must be the node's id."""
        return cls(
            scene_id=scene_id,
            element_id=element_id,
            owner_id=owner_id,
            node_id=WireValue(value, scene_id=scene_id, element_id=element_id).as_str(
                "a node_selected payload (str node_id)"
            ),
        )

    def to_wire_value(self) -> object:
        """Return the wire value a node click sends: the node's id."""
        return self.node_id

    def to_payload(self) -> Mapping[str, object]:
        """Return the published payload: identity plus the clicked ``node_id``."""
        return EventPayload.of(self, self.kind).to_mapping(node_id=self.node_id)
