"""RetiredElements — the element ids one Hub's scene lost."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, final

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["RetiredCause", "RetiredElements"]

type RetiredCause = Literal["replaced", "dismissed", "frame_closed"]


@final
@dataclass(frozen=True, slots=True)
class RetiredElements:
    """Element ids a scene no longer has, in its Hub and across every Hub.

    Two Hubs can hold the same scene id and the same element id, so an id alone
    does not name the interactions that were aimed at it. ``ids`` are the ones no
    scene of the scene's own Hub holds; ``orphaned`` is the subset no scene of any
    Hub holds either.  ``cause`` is why the scene lost them.
    """

    scene: HubScopedKey
    ids: frozenset[str]
    orphaned: frozenset[str]
    cause: RetiredCause

    def covers(self, event: RemoteEventHandlerInvocation) -> bool:
        """Report whether ``event`` was aimed at one of the retired elements.

        An event that names its Hub is lost with the elements of that Hub. One
        that names none (a plain click) could belong to any Hub, so it is lost
        only when no Hub still holds the element.
        """
        if event.scene_id not in (None, self.scene.local):
            return False
        if event.hub_token is None:
            return event.element_id in self.orphaned
        return (
            event.hub_token == self.scene.hub.wire_token
            and event.element_id in self.ids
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
