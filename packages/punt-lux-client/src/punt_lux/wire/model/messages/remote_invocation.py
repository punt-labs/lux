"""Serialized handler invocation for remote execution across tiers."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Final, Literal, Self

from punt_lux.wire.model.heading_interaction import HeadingClicked
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.path_interaction import PathClicked
from punt_lux.wire.model.wikilink_interaction import WikilinkClicked

__all__ = ["RemoteEventHandlerInvocation"]

# Kinds whose value is author-written or screen text the shared interaction log
# must not hold: any session reads that log through ``event_ls``.
_PRIVATE_VALUE_KINDS: Final = frozenset(
    {
        LinkClicked.kind,
        WikilinkClicked.kind,
        HeadingClicked.kind,
        PathClicked.kind,
        "region_selected",
    }
)

_Register = Callable[
    [str, type, Callable[..., dict[str, Any]], Callable[[dict[str, Any]], Any]],
    None,
]


@dataclass(frozen=True, slots=True)
class RemoteEventHandlerInvocation:
    """Report user input or the Display's placement of a frame to its Hub."""

    element_id: str
    action: str
    event_kind: str | None = None  # identifies the event type (e.g. "button_clicked")
    type: Literal["remote_invocation"] = "remote_invocation"
    ts: float | None = None
    # wire payload — shape varies by element kind; never in a repr, so a log
    # line that formats the message cannot carry a link's href.
    value: Any = field(default=None, repr=False)
    scene_id: str | None = None
    # Display-local routing hint for a scene-less (menu) event: the HubId
    # wire_token its menu came from, so delivery names its target fd instead
    # of broadcasting. Never serialized -- absent below, Hub side unread.
    hub_token: str | None = None
    # Hub-local receipt metadata. Never serialized or accepted from a sender.
    received_on: str = field(default="", repr=False, compare=False)

    @property
    def is_placement(self) -> bool:
        """A placement names a frame, independently of the widget being painted."""
        return self.action == "room_placement"

    def targets_widget(self, ids: frozenset[str]) -> bool:
        """Keep placement reports when retiring widgets with matching IDs."""
        return not self.is_placement and self.element_id in ids

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the wire dict; ``hub_token`` never crosses the wire."""
        d: dict[str, Any] = {
            "type": self.type,
            "element_id": self.element_id,
            "action": self.action,
        }
        if self.event_kind is not None:
            d["event_kind"] = self.event_kind
        if self.ts is not None:
            d["ts"] = self.ts
        if self.value is not None:
            d["value"] = self.value
        if self.scene_id is not None:
            d["scene_id"] = self.scene_id
        return d

    def to_log_entry(self) -> dict[str, Any]:
        """Return the entry the Display-wide interaction log keeps for this event.

        A private-valued kind (a link click's href) is logged without its value.
        """
        is_private = self.event_kind in _PRIVATE_VALUE_KINDS
        return {
            "element_id": self.element_id,
            "action": self.action,
            "event_kind": self.event_kind,
            "value": None if is_private else self.value,
            "timestamp": self.ts if self.ts is not None else time.time(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Self:
        """Rebuild from a wire dict; ``hub_token`` defaults, never decoded."""
        return cls(
            element_id=d["element_id"],
            action=d["action"],
            event_kind=d.get("event_kind"),
            ts=d.get("ts"),
            value=d.get("value"),
            scene_id=d.get("scene_id"),
        )

    @classmethod
    def register_codecs(cls, register: _Register) -> None:
        """Register this class's codec into a MessageRegistry."""
        register("remote_invocation", cls, cls.to_dict, cls.from_dict)
