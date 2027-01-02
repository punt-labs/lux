"""Bounded read assembly. No retained peer frames or reusable access tickets."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from hashlib import sha256
from time import monotonic
from typing import TYPE_CHECKING, final

from punt_lux.operations.peer_reads.budget import MAX_REPLY
from punt_lux.operations.peer_reads.pages import Request
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from punt_lux.operations.peer_reads.budget import ReadBudget
    from punt_lux.operations.peer_reads.pages import Channel, Seat
    from punt_lux.wire.operations.room_frames import Coverage, RoomFrame

# Leave room within the CLI's two seconds for RPC polling (100 ms), final
# authorization, serialization and transport. Never reset this per peer or page.
LISTING_SECONDS = 1.0
UNAVAILABLE = OpError(code="not_found", reason="frame unavailable")
PARTIAL = OpError(
    code="not_found", reason="frame unavailable; incomplete Room coverage"
)


@final
@dataclass(frozen=True, slots=True)
class Visit:
    """A trusted roster snapshot; missing channels represent offline members."""

    seat: Seat
    channels: Mapping[str, Channel | None]
    current: Callable[[], bool]
    roster: Callable[[str], Mapping[str, Channel | None]]
    budget: ReadBudget

    def _prefix(self, owner: str) -> str:
        scope = sha256(f"{self.seat.layout}:{owner}".encode()).hexdigest()[:32]
        return f"peer-{scope}-"

    def _live(self, owner: str, channel: Channel) -> bool:
        link = channel.session
        return (
            link.hello.instance_id == owner
            and link.hello.layout_id == self.seat.layout
            and owner != link.local_hello.instance_id
            and self.roster(self.seat.layout).get(owner) is channel
            and link.current()
        )

    def coverage(self) -> Coverage:
        """Report reachability independently of the selected frame."""
        if not self.channels:
            return "local"
        if all(c and self._live(k, c) for k, c in self.channels.items()):
            return "complete"
        return "partial"

    def _fetch(self, owner: str, channel: Channel, frame: str) -> bytearray:
        request = self.seat.start(channel, frame)
        data = bytearray()
        total = 0
        while True:
            reply = self._exchange(request, owner, channel)
            if not reply:
                return bytearray()
            version, total, chunk = request.accept(reply, total)
            data.extend(chunk)
            if len(data) == total:
                return data
            request = Request(ticket=request.ticket, offset=len(data), version=version)

    def _exchange(self, request: Request, owner: str, channel: Channel) -> bytes:
        if not self.current() or not self._live(owner, channel):
            raise ConnectionError("retired visit")
        if not request.ticket.valid(channel.session):
            raise ConnectionError("replaced session")
        reply = channel.request(
            request.model_dump_json().encode(),
            current=lambda: self.current() and self._live(owner, channel),
        )
        if not self.current() or not request.ticket.valid(channel.session):
            raise ConnectionError("stale delivery")
        return reply

    @staticmethod
    def _summaries(data: bytearray, remaining: int) -> list[RoomFrame]:
        if len(data) > remaining:
            raise ValueError("listing exceeds admission budget")
        listing = RoomFrames.model_validate_json(data, strict=True)
        if listing.coverage != "local" or any(
            not re.fullmatch("f-[0-9a-f]{32}", f.frame_id) for f in listing.frames
        ):
            raise ValueError("invalid owner response")
        return listing.frames

    def listing(self, local: RoomFrames) -> RoomFrames | OpError:
        """Keep valid peers and local results if another link cannot answer."""
        deadline = monotonic() + LISTING_SECONDS
        # FrameRPC polls current while sending and awaiting a reply. Expiry
        # cancels only that RPC; delivery still checks the original visit.
        timed = replace(self, current=lambda: monotonic() < deadline and self.current())
        pending: list[tuple[str, Channel, list[RoomFrame]]] = []
        coverage = self.coverage()
        remaining = MAX_REPLY
        for owner, channel in self.channels.items():
            if channel is None:
                continue
            if monotonic() >= deadline:
                coverage = "partial"
                break
            try:
                with self.budget.reserve(owner):
                    data = timed._fetch(owner, channel, "")
                    summaries = self._summaries(data, remaining)
                    remaining -= len(data)
                    del data
                pending.append((owner, channel, summaries))
            except (OSError, ValueError):
                coverage = "partial"
        return self._combine(local, pending, coverage)

    def _combine(
        self,
        local: RoomFrames,
        pending: list[tuple[str, Channel, list[RoomFrame]]],
        coverage: Coverage,
    ) -> RoomFrames | OpError:
        frames = local.frames.copy()
        for owner, channel, results in pending:
            if not self._live(owner, channel):
                coverage = "partial"
                continue
            prefix = self._prefix(owner)
            frames.extend(
                frame.model_copy(update={"frame_id": prefix + frame.frame_id})
                for frame in results
            )
        result = RoomFrames(frames=frames, coverage=coverage)
        return result if self.current() else UNAVAILABLE

    def inspect(self, key: str) -> FrameInspection | OpError:
        """Never broadcast inspection or reveal the reason for an owner denial."""
        denied = PARTIAL if self.coverage() == "partial" else UNAVAILABLE
        for owner, channel in self.channels.items():
            prefix = self._prefix(owner)
            if channel is None or not key.startswith(prefix):
                continue
            frame = key.removeprefix(prefix)
            if not re.fullmatch("f-[0-9a-f]{32}", frame):
                return denied
            try:
                with self.budget.reserve(owner):
                    return self._inspect(owner, channel, frame, denied)
            except (OSError, ValueError):
                return PARTIAL
        return denied

    def _inspect(
        self, owner: str, channel: Channel, frame: str, denied: OpError
    ) -> FrameInspection | OpError:
        data = self._fetch(owner, channel, frame)
        if not data:
            return denied
        result = FrameInspection.model_validate_json(data, strict=True)
        if result.frame_id != frame or result.coverage != "local":
            return denied
        result = result.model_copy(
            update={
                "frame_id": self._prefix(owner) + frame,
                "coverage": self.coverage(),
            }
        )
        return result if self._live(owner, channel) and self.current() else denied
