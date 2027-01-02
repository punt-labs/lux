"""Deliver a control event using its resolved source, never a payload as proof."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from operator import is_
from threading import local
from typing import TYPE_CHECKING, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import ElementId

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from punt_lux.hub.callback_ports import CallbackListener
    from punt_lux.hub.element_invocation_resolver import ResolvedInteraction
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.wire.model.scope import Scope


class _Dispatch(local):
    """Only the synchronous handler can publish on behalf of this control."""

    source: ControlSource | None = None


_dispatch = _Dispatch()


@final
@dataclass(frozen=True, slots=True)
class ControlSource:
    """The Hub resolved this element on a particular Display connection."""

    interaction: ResolvedInteraction
    received_on: str

    @contextmanager
    def firing(self) -> Generator[None]:
        """Restore an enclosing handler even when the inner one raises."""
        previous = _dispatch.source
        _dispatch.source = self
        try:
            yield
        finally:
            _dispatch.source = previous

    def matches(self, payload: Mapping[str, object]) -> bool:
        """Allow omitted IDs on static buttons and reject conflicting IDs."""
        try:
            key = ConnectionScopedId.from_composed(self.interaction.scene_id)
        except ValueError:
            return False
        element = self.interaction.element.id
        return (
            key.connection_id == self.interaction.owner
            and payload.get("scene_id", key.local_id) == key.local_id
            and payload.get("element_id", element) == element
        )

    def live(self, store: HubDisplay, scope: Scope) -> bool:
        """Reject queued input for a replaced, removed or foreign element."""
        target = self.interaction
        if target.owner != scope.connection_id or not store.rooms.accepts(
            self.received_on
        ):
            return False
        element = ElementId(target.element.id)
        try:
            return (
                is_(store.resolve(target.scene_id, element), target.element)
                and store.owner_of(target.scene_id, element) == target.owner
                and not store.is_quarantined(target.scene_id)
            )
        except LookupError:
            return False


@final
@dataclass(frozen=True, slots=True)
class LaunchedControls:
    """A listener may subscribe before launch, with no general Room membership."""

    store: HubDisplay
    scope: Scope
    listener: CallbackListener

    def source(self, payload: Mapping[str, object]) -> ControlSource | None:
        """Only a real control dispatch supplies the scene, even for empty payloads."""
        source = _dispatch.source
        return source if source and source.matches(payload) else None

    def visit(self, source: ControlSource) -> tuple[str, int] | None:
        """Recheck the socket and the exact launched scene at each handoff."""
        with self.store.write_lock():
            if not source.live(self.store, self.scope):
                return None
            scene = source.interaction.scene_id
            frame = self.store.frames.presentation_for(scene).frame_id
            if not self.store.launches.maintains(self.scope, frame, scene):
                return None
            return self.store.rooms.control_visit(self.scope, frame, self.listener)
