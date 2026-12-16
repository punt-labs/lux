"""RetiredElements — the element ids one Hub's scene lost."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["RetiredElements"]


@final
@dataclass(frozen=True, slots=True)
class RetiredElements:
    """Element ids a scene no longer has.

    Two Hubs can hold the same scene id and the same element id, so an id alone
    does not name the interactions that were aimed at it.
    """

    scene: HubScopedKey
    ids: frozenset[str]

    def covers(self, event: RemoteEventHandlerInvocation) -> bool:
        """Report whether ``event`` was aimed at one of the retired elements.

        An event that names its scene or its Hub must name this one; an event
        that names neither (a plain click) is matched on the element id alone.
        """
        return (
            event.element_id in self.ids
            and event.scene_id in (None, self.scene.local)
            and event.hub_token in (None, self.scene.hub.wire_token)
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
