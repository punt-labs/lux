"""Local placement facts supplied by the Hub, never by a request body."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.room_placement import RoomPlacement
    from punt_lux.wire.model.scope import Scope


@dataclass(frozen=True, slots=True)
class PlacedFrame:
    """A frame lifetime and its visibility in the caller's Room."""

    frame_id: str
    generation: FrameGeneration
    minimized: bool
    placement_serial: int = 0

    @property
    def public_id(self) -> str:
        """Name one showing without handing out an owner key or close target.

        This ID grants nothing. The Hub resolves it only within a current grant.
        """
        lifetime = f"{self.generation.boot}:{self.generation.serial}:{self.frame_id}"
        return "f-" + sha256(lifetime.encode()).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class RoomFrameSnapshot:
    """Atomic local grant. Renew revision on every move, even a return."""

    revision: int
    frames: tuple[PlacedFrame, ...]
    room_id: str
    layout_id: str

    def generations(self) -> dict[str, FrameGeneration]:
        """Name the exact lifetimes the store must still hold at delivery."""
        return {frame.frame_id: frame.generation for frame in self.frames}

    def lookup(self, public_id: str) -> PlacedFrame | None:
        """Resolve a read ID only among the frames admitted by this grant."""
        return next(
            (frame for frame in self.frames if frame.public_id == public_id), None
        )

    def retains(self, frame: PlacedFrame, current: RoomFrameSnapshot | None) -> bool:
        """Reject moves of the reader or target, ignoring unrelated windows."""
        return (
            current is not None
            and current.layout_id == self.layout_id
            and current.room_id == self.room_id
            and current.revision == self.revision
            and frame in current.frames
        )

    def version_for(self, ids: set[str]) -> str:
        """Bind a page to the authorized showings and their placement serials."""
        showings = tuple(
            (frame.public_id, frame.placement_serial)
            for frame in self.frames
            if frame.public_id in ids
        )
        return repr((self.room_id, self.revision, showings))


class RoomAuthority(Protocol):
    """Resolve both reader and output placement from trusted local state."""

    def snapshot(self, scope: Scope) -> RoomFrameSnapshot | None:
        """Return an immutable grant or None when unplaced or uncertain.

        Read synchronously under the Hub store lock. The revision must never
        repeat after a reader, frame or session leaves and returns.
        """
        ...


class Unplaced:
    """Deny Room reads before a placement authority is installed."""

    __slots__ = ()

    def snapshot(self, scope: Scope) -> None:
        """No trusted placement exists."""
        del scope


UNPLACED = Unplaced()


class Decisions(Protocol):
    """Read the latest placement for one showing under the Hub store lock."""

    def get(self, frame: str, /) -> RoomPlacement | None:
        """Return no decision for unassigned or withdrawn outputs."""
        ...


@runtime_checkable
class ConfirmedLayout(Protocol):
    """Only a verified Display connection can supply a layout identity."""

    @property
    def layout_id(self) -> str:
        """Return an empty ID on withdrawal or collision."""
        ...


@dataclass(frozen=True, slots=True)
class FrameSource:
    """Sample the live authority again after every move or Display replacement."""

    store: HubDisplay
    decisions: Callable[[], Decisions]
    window: Callable[[Scope], str]

    def snapshot(self, scope: Scope) -> RoomFrameSnapshot | None:
        """Require a live caller window and its own uninterrupted visit."""
        with self.store.write_lock():
            rooms = self.store.rooms
            room = rooms.room_for(scope)
            layout = rooms.layout_for(scope)
            if not room or not layout:
                return None
            frames = self.store.frames
            key = self.window(scope)
            if not key:
                return None
            live = frames.readable_scenes({key: frames.generation_of(key)})
            if not live.get(key):
                return None
            return RoomFrameSnapshot(
                rooms.revision_for(scope), self._members(room), room, layout
            )

    def outputs(self, layout: str, room: str) -> RoomFrameSnapshot | None:
        """Reject a different or unverified layout before examining any frames."""
        with self.store.write_lock():
            decisions = self.decisions()
            if not room or not layout or not isinstance(decisions, ConfirmedLayout):
                return None
            if decisions.layout_id != layout:
                return None
            return RoomFrameSnapshot(
                self.store.rooms.revision, self._members(room), room, layout
            )

    def _members(self, room: str) -> tuple[PlacedFrame, ...]:
        frames = self.store.frames
        keys = dict.fromkeys(
            frames.recorded(sid).frame_id for sid in self.store.all_scene_ids()
        )
        return tuple(
            self._showing(key)
            for key in keys
            if self.store.rooms.frame_room(key) == room
        )

    def _showing(self, key: str) -> PlacedFrame:
        generation = self.store.frames.generation_of(key)
        decision = self.decisions().get(key)
        if decision is None or decision.generation != generation:
            return PlacedFrame(key, generation, minimized=False)
        return PlacedFrame(key, generation, decision.minimized, decision.serial)
