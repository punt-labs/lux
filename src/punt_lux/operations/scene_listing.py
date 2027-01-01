"""SceneListing — build the scene/frame summaries ``list_scenes`` reports.

Split out of ``queries`` (DES-065 OO paydown): grouping scenes by frame, and
reading each scene's owners and quarantine status, is one cohesive concern,
distinct from listing the Hub's connected clients
(:class:`~punt_lux.operations.client_listing.ClientListing`) or walking one
scene's element tree (``QueryOperations._inspect``) -- three different
reasons to change that ``queries.py`` used to bundle into one class. This is
part of the reach-around removal: it reads ``HubDisplay`` directly, the
authoritative store, never the display replica.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.scene_read_shapes import SceneReadShapes
from punt_lux.operations.frame_grouping import FrameAccumulator
from punt_lux.operations.terminal_windows import TerminalWindows
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.publication_id import is_publication
from punt_lux.wire.operations.inspect_scope import HUB_ONLY
from punt_lux.wire.operations.query_scenes import (
    SceneList,
    SceneSummary,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.operations.frame_visibility_proxy import FrameVisibilityProxy
    from punt_lux.operations.room_requests import RoomAccess, RoomRequest
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.scene_presentation import ScenePresentation
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.common import OpError
    from punt_lux.wire.operations.inspect_scope import InspectScope
    from punt_lux.wire.operations.query_ownership import SceneOwner
    from punt_lux.wire.operations.query_quarantine import QuarantineInfo
    from punt_lux.wire.operations.query_visibility import FrameVisibilityState

__all__ = ["SceneListing"]

logger = logging.getLogger(__name__)


@final
class SceneListing:
    """Every scene and frame in the authoritative store, grouped and summarized."""

    _display: HubDisplay
    _seen: FrameVisibilityProxy
    __slots__ = ("_display", "_seen")

    def __new__(cls, display: HubDisplay, seen: FrameVisibilityProxy) -> Self:
        self = super().__new__(cls)
        self._display = display
        self._seen = seen
        return self

    def client_scenes(self) -> tuple[SceneId, ...]:
        """Exclude passive reports from legacy reads before gathering any facts."""
        return tuple(
            sid for sid in self._display.all_scene_ids() if not is_publication(sid)
        )

    def read(self, facts: InspectScope) -> SceneList:
        """List client scenes and their frames from the authoritative store.

        Includes quarantined scenes alongside live ones — quarantine is a
        replication decision, not a deletion, so introspection stays honest
        about the scenes the store still holds. Each summary carries a
        ``status`` discriminator (``"live"`` or ``"quarantined"``) and, when
        quarantined, the :class:`QuarantineInfo` record explaining why.
        Replication reads through :meth:`HubDisplay.live_scene_ids` instead,
        which excludes quarantined scenes at the source.

        ``facts`` may ask for each frame's visibility, which is the one thing
        here the Hub does not hold: where a window sits belongs to the user and
        is never replicated back (DES-088). It is proxied from the running
        display only when asked, so a bare call stays a single Hub-local read and
        never reaches around — the same bargain ``inspect_scene`` strikes for
        painted geometry.
        """
        return self._read(facts, self._seen.of_frames(facts), lambda _: True)

    def terminal_windows(self, scope: Scope) -> SceneList:
        """Read only this authenticated helper's terminal frames, without a lease."""
        with self._display.write_lock():
            return self._read(HUB_ONLY, {}, TerminalWindows(self._display, scope).owns)

    def in_room(
        self, facts: InspectScope, ticket: RoomRequest, rooms: RoomAccess, scope: Scope
    ) -> SceneList | OpError:
        """Ask the Display outside the lock, then select current frames atomically."""
        seen = self._seen.of_frames(facts)
        return ticket.commit(
            ticket.request_id,
            lambda: self._read(facts, seen, lambda fid: rooms.contains(scope, fid)),
        )

    def _read(
        self,
        facts: InspectScope,
        seen: dict[str, FrameVisibilityState],
        include: Callable[[str], bool],
    ) -> SceneList:
        scenes: list[SceneSummary] = []
        frames: dict[str, FrameAccumulator] = {}
        for sid in self.client_scenes():
            presentation = self._display.frames.presentation_for(sid)
            if not include(presentation.frame_id):
                continue
            scenes.append(self._scene_summary(sid, presentation))
            self._gather(frames, presentation).add(str(sid))
        absent = self._seen.absent(facts)
        return SceneList(
            scenes=scenes,
            frames=[
                acc.summary(fid, seen.get(fid, absent)) for fid, acc in frames.items()
            ],
        )

    def quarantine_info(self, scene_id: SceneId) -> QuarantineInfo | None:
        """Return the scene's quarantine read shape, or None if not quarantined.

        Shared with ``QueryOperations.inspect_scene``, which reports the same
        record for the one scene it reads.
        """
        record = self._display.quarantine_record(scene_id)
        if record is None:
            return None
        return SceneReadShapes.quarantine(record)

    def _scene_summary(
        self, sid: SceneId, presentation: ScenePresentation
    ) -> SceneSummary:
        """Build one scene's summary, quarantined or live."""
        quarantine = self.quarantine_info(sid)
        return SceneSummary(
            scene_id=str(sid),
            local_id=self.local_id_of(sid),
            element_count=self._display.element_count(sid),
            frame_id=presentation.frame_id,
            owners=self._owners_of(sid),
            status="quarantined" if quarantine is not None else "live",
            quarantine=quarantine,
        )

    @staticmethod
    def _gather(
        frames: dict[str, FrameAccumulator], presentation: ScenePresentation
    ) -> FrameAccumulator:
        """Return the accumulator for this scene's frame, starting one if needed."""
        return frames.setdefault(
            presentation.frame_id,
            FrameAccumulator(
                title=presentation.frame_title or presentation.frame_id,
                layout=presentation.frame_layout or "tab",
            ),
        )

    def _owners_of(self, scene_id: SceneId) -> list[SceneOwner]:
        """Return the scene's distinct owners as introspection read shapes."""
        return SceneReadShapes.owners(self._display.scene_owners(scene_id))

    @staticmethod
    def local_id_of(scene_id: SceneId | str) -> str:
        """Return the caller's own label for a store key, composed or not.

        Passive publications have a Hub-generated lifetime key. Client scenes
        have a composed name (DES-086). A key installed
        through a lower-level API directly carries no separator at all; it is
        reported as-is rather than raising, but logged — a DES-086 invariant
        violation worth knowing about, not silently absorbed. Shared with
        :class:`~punt_lux.operations.client_listing.ClientListing`, which
        strips the same composed keys for ``owned_scenes``.
        """
        if is_publication(scene_id):
            return str(scene_id)
        try:
            return ConnectionScopedId.from_composed(str(scene_id)).local_id
        except ValueError:
            logger.warning("non-composed store key at introspection: %r", scene_id)
            return str(scene_id)
