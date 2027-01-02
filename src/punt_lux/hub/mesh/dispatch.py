"""Multiplex Room presence, board repair and public reads on authenticated TLS."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Literal, Protocol, Self, final, runtime_checkable

from punt_lux.hub.mesh.link import RoomSession
from punt_lux.hub.mesh.link.runtime import notify_roster, saved_layouts
from punt_lux.hub.mesh.presence import PeerPresence, PresenceSource
from punt_lux.wire.mesh.framing import RoomFrame
from punt_lux.wire.mesh.presence import PresenceMessage, PresenceSession

type Placements = Callable[[str], Mapping[str, str]]
type BoardHandler = Callable[[BoardLink], Awaitable[None]]
type ReadHandler = Callable[[ReadLink], Awaitable[None]]

_log = logging.getLogger(__name__)


@runtime_checkable
class _SavedPeers(Protocol):
    """Read offline expectations independently of transport credentials."""

    def expected_peers(self, layout: str) -> tuple[str, ...]: ...


@final
class _Window:
    """Bound both ends without ever waiting for an application inside the reader.

    B and I carry opaque payloads. Lowercase b and i return one transport
    credit in FIFO order on dequeue. They never acknowledge a board commit.
    The two queues together take at most 52 MiB across 63 peers, leaving
    control and presence independent of application queue occupancy.
    """

    _tag: Literal[b"B", b"I"]
    _writer: asyncio.Lock
    _sending: asyncio.Lock
    _space: asyncio.Event
    _outstanding: list[int]
    _inbox: asyncio.Queue[tuple[float, bytes]]
    _credits: asyncio.Queue[bytes]
    _limit: int
    _queued: int
    _closed: bool

    def __new__(
        cls,
        tag: Literal[b"B", b"I"],
        writer: asyncio.Lock,
        returns: asyncio.Queue[bytes],
    ) -> Self:
        self = super().__new__(cls)
        self._tag = tag
        self._writer = writer
        self._sending = asyncio.Lock()
        self._space = asyncio.Event()
        self._outstanding = []
        self._inbox = asyncio.Queue(4 if tag == b"B" else 8)
        self._credits = returns
        self._limit = (320 if tag == b"B" else 512) * 1024
        self._queued = 0
        self._closed = False
        return self

    def close(self) -> None:
        self._closed = True
        self._space.set()
        self._inbox.shutdown(immediate=True)

    def current(self, session: RoomSession) -> bool:
        return not self._closed and session.current()

    def _check(self, session: RoomSession) -> None:
        if not self.current(session):
            raise ConnectionError("retired Room stream")

    def accept(self, payload: bytes) -> None:
        if self._closed:
            return
        if (
            not payload
            or self._inbox.full()
            or self._queued + len(payload) > self._limit
        ):
            raise ValueError("invalid Room transport window")
        self._queued += len(payload)
        self._inbox.put_nowait((time.monotonic(), payload))

    def release(self) -> None:
        if not self._outstanding:
            raise ValueError("unsolicited Room credit")
        self._outstanding.pop(0)
        self._space.set()

    async def _reserve(self, session: RoomSession, size: int) -> None:
        while (
            len(self._outstanding) >= self._inbox.maxsize
            or sum(self._outstanding) + size > self._limit
        ):
            self._check(session)
            if self._tag == b"I":
                raise BlockingIOError("peer read inbox busy")
            self._space.clear()
            await self._space.wait()

    async def send(self, session: RoomSession, payload: bytes) -> None:
        self._check(session)
        if not 0 < len(payload) <= RoomFrame.LIMIT - 2:
            raise ValueError("invalid Room message length")
        if self._sending.locked():
            raise BlockingIOError("Room sender busy")
        async with self._sending, asyncio.timeout(15):
            await self._reserve(session, len(payload))
            async with self._writer:
                self._check(session)
                self._outstanding.append(len(payload))
                await session.send(self._tag + payload)

    async def receive(self, session: RoomSession) -> bytes:
        while True:
            self._check(session)
            try:
                queued, payload = await self._inbox.get()
            except asyncio.QueueShutDown as exc:
                raise ConnectionError("retired Room stream") from exc
            self._inbox.task_done()
            self._queued -= len(payload)
            self._check(session)
            self._credits.put_nowait(self._tag.lower())
            if self._tag == b"B" or time.monotonic() - queued < 15:
                return payload


@final
@dataclass(frozen=True, slots=True, eq=False)
class BoardLink:
    """A single board consumer shares a serialized writer with presence."""

    session: RoomSession
    _window: _Window

    def current(self) -> bool:
        """Check immediately before releasing data or committing received rows."""
        return self._window.current(self.session)

    def stop_board_stream(self) -> None:
        """Reject board work without closing the shared transport."""
        self._window.close()

    async def send(self, payload: bytes) -> None:
        """Write a board frame without accumulating waiting producers."""
        await self._window.send(self.session, payload)

    async def receive(self) -> bytes:
        """Receive only board frames; never deliver queued data after retirement."""
        return await self._window.receive(self.session)


@final
@dataclass(frozen=True, slots=True, eq=False)
class ReadLink:
    """Public-read transport only. The read protocol owns request authorization."""

    session: RoomSession
    _window: _Window

    def current(self) -> bool:
        """Check the authenticated session before releasing a request or reply."""
        return self._window.current(self.session)

    async def send(self, payload: bytes) -> None:
        """Send one read frame or raise BlockingIOError when the peer is busy."""
        await self._window.send(self.session, payload)

    async def receive(self) -> bytes:
        """Deliver read traffic within the queue deadline and current session."""
        return await self._window.receive(self.session)


@final
class _Exchange:
    """One session's presence sequence, board inbox and refresh events."""

    _session: RoomSession
    _source: PresenceSource
    _peer: PeerPresence
    _writer: asyncio.Lock
    _credits: asyncio.Queue[bytes]
    _board: _Window
    _reads: _Window
    _changed: asyncio.Event
    _refresh: bool
    _received: float
    _published: tuple[tuple[str, str, float], ...]

    def __new__(cls, session: RoomSession) -> Self:
        self = super().__new__(cls)
        self._session = session
        self._source = PresenceSource(PresenceSession.from_hello(session.local_hello))
        self._peer = PeerPresence(PresenceSession.from_hello(session.hello))
        self._writer = asyncio.Lock()
        self._credits = asyncio.Queue(12)
        self._board = _Window(b"B", self._writer, self._credits)
        self._reads = _Window(b"I", self._writer, self._credits)
        self._changed = asyncio.Event()
        self._refresh = False
        self._received = float("-inf")
        self._published = ()
        return self

    def current(self) -> bool:
        return self._session.current()

    def fresh(self) -> bool:
        return time.monotonic() - self._received < 30

    def members(self) -> dict[str, str]:
        return self._peer.members(now=time.monotonic()) if self.current() else {}

    def residents(self, room: str, now: float) -> tuple[str, ...]:
        """Read immutable entries from any thread without advancing peer state."""
        if self._session.retired:
            return ()
        return tuple(
            key
            for key, here, expiry in self._published
            if here == room and now < expiry
        )

    def changed(self) -> None:
        self._changed.set()

    async def run(
        self,
        placements: Placements,
        board: BoardHandler | None,
        reads: ReadHandler | None,
    ) -> None:
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self._publish(placements))
                tasks.create_task(self._read())
                tasks.create_task(self._return_credits())
                if board is not None:
                    tasks.create_task(self._serve_board(board))
                else:
                    self._board.close()
                if reads is not None:
                    tasks.create_task(self._serve_reads(reads))
                else:
                    self._reads.close()
        finally:
            self._board.close()
            self._reads.close()
            self._published = ()
            self._peer.disconnect()

    async def _serve_board(self, handler: BoardHandler) -> None:
        try:
            await handler(BoardLink(self._session, self._board))
        finally:
            self._board.close()
        raise ConnectionError("board handler ended")

    async def _serve_reads(self, handler: ReadHandler) -> None:
        try:
            await handler(ReadLink(self._session, self._reads))
        except (BlockingIOError, TimeoutError) as error:
            _log.warning(
                "Room read handler stopped (%s); public reads unavailable",
                type(error).__name__,
            )
        finally:
            self._reads.close()

    async def _return_credits(self) -> None:
        while True:
            tag = await self._credits.get()
            async with self._writer:
                await self._session.send(tag)
            self._credits.task_done()

    async def _read(self) -> None:
        while True:
            payload = await self._session.receive()
            if payload == b"R":
                self._refresh = True
                self.changed()
            elif payload.startswith(b"P"):
                await self._presence(PresenceMessage.decode(payload[1:]))
            elif payload == b"b":
                self._board.release()
            elif payload == b"i":
                self._reads.release()
            elif payload.startswith(b"B"):
                self._board.accept(payload[1:])
            elif payload.startswith(b"I"):
                self._reads.accept(payload[1:])
            else:
                raise ValueError("unsupported Room payload")

    async def _presence(self, message: PresenceMessage) -> None:
        now = time.monotonic()
        outcome = self._peer.receive(message, now=now)
        if outcome == "resnapshot":
            self._published = ()
            self._received = float("-inf")
            async with self._writer:
                await self._session.send(b"R")
        elif outcome == "applied":
            self._published = self._peer.published()
            if message.kind == "snapshot":
                self._received = now

    async def _send(self, message: PresenceMessage) -> None:
        async with self._writer:
            await self._session.send(b"P" + message.encode())

    async def _publish(self, placements: Placements) -> None:
        previous: dict[str, str] = {}
        while True:
            self._changed.clear()
            local = placements(self._session.hello.layout_id)
            if len(local) > PresenceMessage.MAX_PAGES * PresenceMessage.PAGE_SIZE:
                raise ValueError("too many local participants")
            current = dict(local)
            snapshot = self._source.snapshot if self._refresh else self._source.due
            self._refresh = False
            pages = snapshot(current, now=time.monotonic())
            if pages:
                for page in pages:
                    await self._send(page)
            else:
                await self._changes(previous, current)
            previous = current
            try:
                await asyncio.wait_for(self._changed.wait(), 1)
            except TimeoutError:
                continue

    async def _changes(self, previous: dict[str, str], current: dict[str, str]) -> None:
        for lifetime in previous.keys() - current.keys():
            await self._send(self._source.withdraw(lifetime))
        for lifetime, room in current.items():
            if previous.get(lifetime) != room:
                await self._send(self._source.move(lifetime, room))


@final
class MeshDispatch:
    """Use one dispatcher per Hub loop; one application handler per live pair."""

    _placements: Placements
    _board: BoardHandler | None
    _reads: ReadHandler | None
    _links: dict[tuple[str, str], _Exchange]
    _readers: tuple[tuple[tuple[str, str], _Exchange], ...]

    def __new__(
        cls,
        placements: Placements = lambda _: {},
        board: BoardHandler | None = None,
        *,
        reads: ReadHandler | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._placements = placements
        self._board = board
        self._reads = reads
        self._links = {}
        self._readers = ()
        return self

    def expected_layouts(self) -> tuple[str, ...]:
        """Only the board retains expected peers across restarts."""
        return saved_layouts(self._board)

    def restore_reads(self, layout: str) -> None:
        """Mark peers as missing without changing the board or opening links."""
        board: object = self._board
        if isinstance(board, _SavedPeers):
            notify_roster(self._reads, layout, board.expected_peers(layout))

    def expect(self, layout: str, peers: tuple[str, ...]) -> None:
        """Tell application handlers which peers should contribute data."""
        notify_roster(self._reads, layout, peers)
        notify_roster(self._board, layout, peers)

    async def __call__(self, session: RoomSession) -> None:
        key = session.hello.layout_id, session.peer.instance_id
        exchange = _Exchange(session)
        self._links[key] = exchange
        self._readers = tuple(self._links.items())
        try:
            await exchange.run(self._placements, self._board, self._reads)
        finally:
            if self._links.get(key) is exchange:
                del self._links[key]
                self._readers = tuple(self._links.items())

    def residents(self, layout_id: str, room_id: str) -> tuple[tuple[str, str], ...]:
        """Read only current remote participants scoped by store and Room."""
        now = time.monotonic()
        return tuple(
            (peer, key)
            for (layout, peer), exchange in self._readers
            if layout == layout_id
            for key in exchange.residents(room_id, now)
        )

    def changed(self, layout_id: str) -> None:
        """Notify peers immediately after a placement update on the Hub loop."""
        for (layout, _), exchange in self._links.items():
            if layout == layout_id:
                exchange.changed()

    def members(self, layout_id: str, instance_id: str) -> dict[str, str]:
        """Return fresh display-only presence; never grant access from this view."""
        exchange = self._links.get((layout_id, instance_id))
        return exchange.members() if exchange else {}

    def status(self) -> str:
        """Report transport and snapshot counts independently of board repair."""
        active = [exchange for exchange in self._links.values() if exchange.current()]
        fresh = sum(exchange.fresh() for exchange in active)
        return f"{len(active)} authenticated links, {fresh} presence snapshots."
