"""Resolve owner-scoped frame keys and live terminal claims under the store lock."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.id_separator import ID_SEPARATOR
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.kept_frame import KeptFrame
from punt_lux.wire.model.publication_id import is_publication

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from punt_lux.hub.client_session import ClientSession
    from punt_lux.hub.frame_generations import FrameGenerations
    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.outside_clients import OutsideClients
    from punt_lux.hub.room_snapshot import Decisions
    from punt_lux.hub.room_visits import RoomVisits
    from punt_lux.hub.scene_presentation import ScenePresentationRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.scope import Scope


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

    @staticmethod
    def visible(matches: list[str], places: Decisions) -> str:
        """Require exactly one helper and a visible Display decision."""
        if len(matches) != 1:
            return ""
        frame = matches[0]
        decision = places.get(frame)
        return frame if decision and not decision.minimized else ""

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

    def by_session(
        self, live: Mapping[ConnectionId, ClientSession], scenes: Iterable[SceneId]
    ) -> dict[str, list[str]]:
        """Index actual terminal roots once, retaining conflicting live claims."""
        claims: dict[str, list[str]] = {}
        helpers = {
            owner
            for owner, client in live.items()
            if client.identity and client.identity.is_terminal_daemon
        }
        for scene in scenes:
            owner, separator, session = scene.partition(ID_SEPARATOR + "terminal-")
            if separator and owner in helpers and self._shows(scene, session):
                claims.setdefault(session, []).append(scene)
        return claims

    def moved(self, frame: str, visits: RoomVisits) -> None:
        """Retire this visit and any others affected by a second terminal claim."""
        visits.moved(frame)
        for root in self._store.scene_roots(SceneId(frame)):
            if isinstance(root, TerminalElement):
                claims = self.matching(root.session)
                if frame in claims:
                    for other in claims:
                        visits.moved(other)


@final
class ContactWindows:
    """Index occupied windows and terminal claims for one locked inventory read."""

    _live: Mapping[ConnectionId, ClientSession]
    _outside: OutsideClients
    _places: Decisions
    _occupied: set[str]
    _terminals: dict[str, list[str]]
    __slots__ = ("_live", "_occupied", "_outside", "_places", "_terminals")

    def __new__(
        cls,
        store: HubDisplay,
        live: Mapping[ConnectionId, ClientSession],
        outside: OutsideClients,
        terminals: TerminalClaims,
        places: Decisions,
    ) -> Self:
        self = super().__new__(cls)
        self._live = live
        self._outside = outside
        self._places = places
        scenes = store.all_scene_ids()
        self._occupied = {store.frames.recorded(scene).frame_id for scene in scenes}
        self._terminals = terminals.by_session(live, scenes)
        return self

    def window(self, scope: Scope) -> str:
        """Resolve an observed contact, never a click or a delegated read."""
        if scope.origin:
            matches = self._terminals.get(scope.origin.session, [])
            frame = TerminalClaims.visible(matches, self._places)
            return frame if frame in self._occupied else ""
        owner = scope.connection_id
        return self._outside.live_window(
            owner, self._live.get(owner), self._occupied.__contains__
        )
