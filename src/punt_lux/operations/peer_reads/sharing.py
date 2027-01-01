"""Bind the Hub's verified placement to the dedicated public-read channel."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.operations.peer_reads.exchange import PeerReads
from punt_lux.operations.peer_reads.owner import FrameOwner
from punt_lux.operations.peer_reads.pages import Seat
from punt_lux.operations.peer_reads.peers import FramePeers
from punt_lux.operations.room_reads import RoomReads

if TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from contextlib import AbstractContextManager

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.room_snapshot import FrameSource, RoomFrameSnapshot
    from punt_lux.wire.model.scope import Scope

    type Hold = Callable[[Scope], AbstractContextManager[tuple[str, str, str] | None]]


@final
class FrameSharing:
    """One reader and one dispatcher callback per Hub, sharing a frame source."""

    __slots__ = ("_hold_seat", "_peers", "_reader", "_reads", "_source")
    _reader: PeerReads
    _hold_seat: Hold
    _source: FrameSource
    _peers: FramePeers
    _reads: RoomReads

    def __new__(
        cls,
        store: HubDisplay,
        hold: Hold,
        expected: Callable[[str], Collection[str]],
    ) -> Self:
        self = super().__new__(cls)
        self._hold_seat = hold
        self._source = store.rooms.frame_source()
        self._peers = FramePeers(FrameOwner(store, self.outputs), expected)
        self._reader = PeerReads(self.placement, self._peers.roster)
        self._reads = RoomReads(store, self._source, self._reader)
        return self

    @property
    def reader(self) -> PeerReads:
        """Return the shared peer reader used by guarded Hub operations."""
        return self._reader

    @property
    def reads(self) -> RoomReads:
        """Return the reader for the Hub's frame operations."""
        return self._reads

    @property
    def peers(self) -> FramePeers:
        """Return the handler for MeshDispatch's reads argument."""
        return self._peers

    def placement(self, scope: Scope) -> Seat | None:
        """Bind the verified process lifetime to the current reader visit."""
        with self._hold_seat(scope) as seat:
            if seat is None:
                return None
            room, author, layout = seat
            grant = self._source.snapshot(scope)
            if grant is None or grant.room_id != room or not author or not layout:
                return None
            return Seat(
                layout=layout, room=room, caller=author, revision=str(grant.revision)
            )

    def outputs(self, layout: str, room: str) -> RoomFrameSnapshot | None:
        """Read only this Hub's outputs in a confirmed layout and Room."""
        return self._source.outputs(layout, room)
