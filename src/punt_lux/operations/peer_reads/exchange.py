"""Admit peer work only for a placed caller and the current trusted roster."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, final

from punt_lux.operations.peer_reads.budget import ReadBudget
from punt_lux.operations.peer_reads.client import PARTIAL, UNAVAILABLE, Visit
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from punt_lux.operations.peer_reads.pages import Channel, Seat
    from punt_lux.operations.peer_reads.projection import Projection
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames


@final
@dataclass(frozen=True, slots=True)
class PeerReads:
    """Inject trusted local visits and a snapshot of all expected peer links.

    A seat revision must change on every move, expiry, lifetime change or
    learned frame invalidation. Disconnected roster entries map to None.
    """

    placement: Callable[[Scope], Seat | None]
    roster: Callable[[str], Mapping[str, Channel | None]]
    _budget: ReadBudget = field(default_factory=ReadBudget, init=False)

    def _visit(self, scope: Scope, local: Projection) -> Visit | None:
        grant = local.grant()
        if grant is None or (seat := self.placement(scope)) is None:
            return None
        if grant.room_id != seat.room or str(grant.revision) != seat.revision:
            return None
        channels = self.roster(seat.layout)
        if len(channels) > 63:
            raise ValueError("oversized Room roster")

        def current() -> bool:
            latest = local.grant()
            return (
                latest is not None
                and latest.revision == grant.revision
                and latest.room_id == grant.room_id
                and self.placement(scope) == seat
            )

        return Visit(seat, dict(channels), current, self.roster, self._budget)

    def listing(self, scope: Scope, local: Projection) -> RoomFrames | OpError:
        """Include live local frames and independently authorized peer summaries."""
        visit = self._visit(scope, local)
        if visit is None:
            return UNAVAILABLE
        result = local.listing()
        if isinstance(result, OpError):
            return result
        combined = visit.listing(result)
        if not visit.current() or local.listing() != result:
            return UNAVAILABLE
        return combined

    def inspect(
        self, scope: Scope, local: Projection, frame_id: str
    ) -> FrameInspection | OpError:
        """Keep local and peer IDs disjoint, even when names are reused."""
        visit = self._visit(scope, local)
        if visit is None:
            return UNAVAILABLE
        if frame_id.startswith("peer-"):
            return visit.inspect(frame_id)
        result = local.inspect(frame_id)
        coverage = visit.coverage()
        if isinstance(result, OpError) or not visit.current():
            return PARTIAL if coverage == "partial" else UNAVAILABLE
        return result.model_copy(update={"coverage": coverage})
