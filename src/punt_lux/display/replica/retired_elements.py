"""RetiredElements — the element ids one Hub's scene lost."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, final

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["RetiredCause", "RetiredElements"]

type RetiredCause = Literal[
    "replaced", "cleared", "dismissed", "frame_closed", "moved", "purged"
]


@final
@dataclass(frozen=True, slots=True)
class RetiredElements:
    """Element ids one Hub's scene no longer has.

    Every interaction from a scene element names the Hub and scene that painted
    it, so an interaction is lost with exactly the element of that Hub's scene and
    with nothing else. ``cause`` is why the scene lost them.
    """

    scene: HubScopedKey
    ids: frozenset[str]
    cause: RetiredCause

    def covers(self, event: RemoteEventHandlerInvocation) -> bool:
        """Report whether ``event`` was aimed at one of the retired elements."""
        return (
            event.hub_token == self.scene.hub.wire_token
            and event.scene_id == self.scene.local
            and event.targets_widget(self.ids)
        )

    def partition(
        self, events: Iterable[RemoteEventHandlerInvocation]
    ) -> tuple[list[RemoteEventHandlerInvocation], list[RemoteEventHandlerInvocation]]:
        """Split ``events`` into the survivors and those a retired element drops."""
        kept: list[RemoteEventHandlerInvocation] = []
        gone: list[RemoteEventHandlerInvocation] = []
        for event in events:
            (gone if self.covers(event) else kept).append(event)
        return kept, gone
