"""Resolve owner-scoped frame keys and live terminal claims under the store lock."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.kept_frame import KeptFrame
from punt_lux.wire.model.publication_id import is_publication

if TYPE_CHECKING:
    from punt_lux.hub.frame_generations import FrameGenerations
    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.room_visits import RoomVisits
    from punt_lux.hub.scene_presentation import ScenePresentationRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_generation import FrameGeneration


@final
@dataclass(frozen=True, slots=True)
class FrameKey:
    """Interpret a Hub frame ID without treating a publication as a client."""

    value: str

    @property
    def publication(self) -> bool:
        """Whether only a user close or expiry may revoke this report."""
        return is_publication(self.value)

    @property
    def owner(self) -> ConnectionId:
        """Return the connection owning a client frame."""
        return ConnectionScopedId.from_composed(self.value).connection_id

    def live_scene(
        self, frames: FrameLifecycle, scene: str, generation: FrameGeneration
    ) -> SceneId | None:
        """Accept a Display reference only for the current nonempty showing."""
        sid = SceneId(scene)
        if (
            frames.generation_of(self.value) != generation
            or sid not in frames.scenes_in_frame(self.value)
            or not frames.has_content(self.value)
        ):
            return None
        return sid

    def retained(
        self, frames: ScenePresentationRegistry, generations: FrameGenerations
    ) -> KeptFrame:
        """Describe a surviving window and its ordered scenes in the owner's names."""
        return KeptFrame.from_composed(
            self.value,
            generations.generation_of(self.value),
            tuple(frames.scenes_in_frame(self.value)),
        )


@final
@dataclass(frozen=True, slots=True)
class TerminalClaims:
    """Match terminal sessions against the live helpers that display them."""

    _store: HubDisplay
    _clients: HubClientRegistry

    def matching(self, session: str) -> list[str]:
        """Keep all claims so duplicate terminal names cannot select a helper."""
        matches: list[str] = []
        for owner, client in self._clients.live_sessions().items():
            if client.identity is None or not client.identity.is_terminal_daemon:
                continue
            frame = ConnectionScopedId.compose(owner, f"terminal-{session}")
            if self._shows(frame, session):
                matches.append(frame)
        return matches

    def _shows(self, frame: str, session: str) -> bool:
        return any(
            isinstance(root, TerminalElement) and root.session == session
            for root in self._store.scene_roots(SceneId(frame))
        )

    def moved(self, frame: str, visits: RoomVisits) -> None:
        """Retire this visit and any others affected by a second terminal claim."""
        visits.moved(frame)
        for root in self._store.scene_roots(SceneId(frame)):
            if isinstance(root, TerminalElement):
                claims = self.matching(root.session)
                if frame in claims:
                    for other in claims:
                        visits.moved(other)
