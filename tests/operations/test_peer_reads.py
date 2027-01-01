"""Independent frame stores joined only through serialized read requests."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.room_snapshot import FrameSource, PlacedFrame, RoomFrameSnapshot
from punt_lux.operations.peer_reads.budget import MAX_REPLY, ReadBudget
from punt_lux.operations.peer_reads.exchange import PeerReads
from punt_lux.operations.peer_reads.owner import FrameOwner
from punt_lux.operations.peer_reads.pages import CHUNK, Request, Seat
from punt_lux.operations.peer_reads.peers import FramePeers
from punt_lux.operations.peer_reads.rpc import FrameRPC
from punt_lux.operations.peer_reads.sharing import FrameSharing
from punt_lux.operations.room_reads import RoomReads
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames
from tests.hub.test_room_placement import BLUE, GOLD
from tests.hub.test_room_snapshot import Resident
from tests.rest._fakes import DEFAULT_CONNECTION, make_client

SCOPE = Scope.in_process(DEFAULT_CONNECTION)
OWNER = "b" * 32


def test_no_overcommit() -> None:
    budget = ReadBudget()
    with ExitStack() as stack:
        for key in "abcd":
            stack.enter_context(budget.reserve(key))
        with pytest.raises(BlockingIOError), budget.reserve("e"):
            pytest.fail("fifth assembly admitted")
    with budget.reserve("a"), pytest.raises(BlockingIOError), budget.reserve("a"):
        pytest.fail("duplicate assembly admitted")


def test_missing_layout_cannot_authorize_a_peer() -> None:
    store = Store("private")

    @contextmanager
    def unverified(scope: Scope) -> Generator[None]:
        assert scope == SCOPE
        yield None

    sharing = FrameSharing(store.display, unverified, lambda _: [OWNER])
    assert sharing.placement(SCOPE) is None
    assert sharing.outputs("layout", "room") is None
    assert sharing.outputs("", "room") is None
    assert isinstance(sharing.reads.listing(SCOPE), OpError)


def test_reader_visit_and_output_serial_follow_live_placements() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    bob = Resident(store, "Bob")
    bob.move(BLUE)
    bob.show("output")
    bob.move(BLUE, "output", minimized=True)
    rooms = store.display.rooms

    @contextmanager
    def hold(scope: Scope) -> Generator[tuple[str, str, str] | None]:
        with store.display.write_lock():
            room = rooms.room_for(scope)
            yield (room, "verified-author", "layout") if room else None

    sharing = FrameSharing(store.display, hold, lambda _: ())
    before = sharing.placement(bob.scope)
    assert before and before.caller == "verified-author" and before.room == BLUE
    grant = rooms.frame_source().snapshot(bob.scope)
    assert grant is not None
    [output] = [p for p in grant.frames if p.minimized]
    assert output.placement_serial == bob.serial
    listing = sharing.reads.listing(bob.scope)
    assert isinstance(listing, RoomFrames) and listing.coverage == "local"
    bob.move(GOLD)
    bob.move(BLUE)
    assert sharing.placement(bob.scope) != before
    bob.move(BLUE, minimized=True)
    assert sharing.placement(bob.scope) is None


def test_owner_rechecks_layout_and_frame_location() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    bob = Resident(store, "Bob")
    bob.move(BLUE)
    display = store.display

    class Verified(dict[str, RoomPlacement]):
        layout_id = "layout"

    decisions = Verified()
    source = FrameSource(display, lambda: decisions, lambda _: "")
    snapshot = source.outputs("layout", BLUE)
    assert snapshot and len(snapshot.frames) == 1
    assert source.outputs("other", BLUE) is None
    bob.move(GOLD)
    empty = source.outputs("layout", BLUE)
    assert empty and not empty.frames
    decisions.layout_id = ""
    assert source.outputs("layout", GOLD) is None


@dataclass
class Identity:
    instance_id: str
    layout_id: str = "layout"


@dataclass
class Link:
    hello: Identity
    local_hello: Identity
    session_id: str = "c" * 128
    live: bool = True

    def current(self) -> bool:
        return self.live


class Store:
    def __init__(self, text: str) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        self.display = factory.display
        client = make_client(factory=factory)
        elements = [
            {"kind": "text", "id": "public", "content": text},
            {
                "kind": "button",
                "id": "action",
                "label": "Retest",
                "publish": {"topic": "private", "payload": {"update_token": "secret"}},
            },
            {
                "kind": "input_text",
                "id": "private",
                "label": "Key",
                "value": "secret",
            },
        ]
        body = {"scene_id": "one", "elements": elements}
        assert client.put("/scenes/one", json=body).is_success
        key = ConnectionScopedId.compose(DEFAULT_CONNECTION, "one")
        self.frame = PlacedFrame(key, self.display.frames.generation_of(key), True)
        self.revision = 1

    def snapshot(self, scope: Scope) -> RoomFrameSnapshot:
        assert scope == SCOPE
        return RoomFrameSnapshot(self.revision, (self.frame,), "room", "layout")

    def outputs(self, layout: str, room: str) -> RoomFrameSnapshot | None:
        return self.snapshot(SCOPE) if (layout, room) == ("layout", "room") else None


class Pair:
    def __init__(self, text: str = "remote") -> None:
        self.reader = Store("local")
        self.publisher = Store(text)
        self.owner = FrameOwner(self.publisher.display, self.publisher.outputs)
        self.session = Link(Identity(OWNER), Identity("a" * 32))
        self.reverse = Link(self.session.local_hello, self.session.hello)
        self.seat = Seat(layout="layout", room="room", caller="reader", revision="1")
        self.reads = RoomReads(
            self.reader.display,
            self.reader,
            PeerReads(lambda _: self.seat, lambda _: {OWNER: self}),
        )
        self.pages = 0
        self.change = ""
        self.previous = b""

    def request(self, payload: bytes, *, current: Callable[[], bool]) -> bytes:
        assert current()
        assert not self.reader.display.write_lock().holds_here()
        if self.change == "timeout":
            raise TimeoutError
        if self.change == "late":
            return self.previous
        reply = self.owner.respond(self.reverse, payload)
        self.previous = reply
        assert len(reply) <= CHUNK + 56
        assert b"secret" not in reply
        self.pages += 1
        if self.change == "reader":
            self.reader.revision += 1
        if self.change == "owner":
            self.publisher.revision += 1
        if self.change == "replacement":
            self.publisher = Store("replacement")
            self.owner = FrameOwner(self.publisher.display, self.publisher.outputs)
        if self.change == "disconnect":
            self.session.live = False
        if self.change == "seat":
            self.seat = self.seat.model_copy(update={"revision": "returned"})
        return reply

    def remote_id(self) -> str:
        result = self.reads.listing(SCOPE)
        assert isinstance(result, RoomFrames) and result.coverage == "complete"
        assert len(result.frames) == 2
        assert result.frames[0].frame_id == self.reader.frame.public_id
        return result.frames[1].frame_id


def test_paged_public_read() -> None:
    text = "remote" * 25000
    pair = Pair(text)
    key = pair.remote_id()
    result = pair.reads.inspect(key, SCOPE)
    assert isinstance(result, FrameInspection) and result.minimized
    assert result.frame_id == key and result.coverage == "complete"
    assert result.provenance.client == "rest-test"
    assert result.scenes[0].elements[0].resolved_props["content"] == text
    assert "publish" not in result.model_dump_json()
    assert "secret" not in result.model_dump_json()
    assert pair.pages >= 4


@pytest.mark.parametrize(
    "change", ["reader", "owner", "disconnect", "seat", "replacement"]
)
def test_stale_page_never_delivers(change: str) -> None:
    pair = Pair("x" * 80000)
    key = pair.remote_id()
    pair.change = change
    assert isinstance(pair.reads.inspect(key, SCOPE), OpError)
    assert pair.pages == (3 if change in {"owner", "replacement"} else 2)


def test_disconnect_keeps_local_coverage() -> None:
    pair = Pair()
    key = pair.remote_id()
    pair.session.live = False
    listing = pair.reads.listing(SCOPE)
    assert isinstance(listing, RoomFrames) and listing.coverage == "partial"
    assert [f.frame_id for f in listing.frames] == [pair.reader.frame.public_id]
    assert isinstance(pair.reads.inspect(key, SCOPE), OpError)


def test_owner_denies_foreign_and_absent_identically() -> None:
    pair = Pair()
    key = pair.remote_id()
    absent = key[:-32] + "0" * 32
    denied = pair.reads.inspect(absent, SCOPE)
    assert denied == OpError(code="not_found", reason="frame unavailable")
    pair.seat = pair.seat.model_copy(update={"room": "elsewhere"})
    assert pair.reads.inspect(key, SCOPE) == denied
    assert pair.previous == b""


def test_timeout_and_late_reply_retire_only_the_read() -> None:
    pair = Pair()
    key = pair.remote_id()
    assert isinstance(pair.reads.inspect(key, SCOPE), FrameInspection)
    pair.change = "timeout"
    listing = pair.reads.listing(SCOPE)
    assert isinstance(listing, RoomFrames) and listing.coverage == "partial"
    pair.change = "late"
    assert isinstance(pair.reads.inspect(key, SCOPE), OpError)
    pair.change = ""
    assert isinstance(pair.reads.inspect(key, SCOPE), FrameInspection)


def test_wrong_layout_or_session_rejected_before_lookup() -> None:
    pair = Pair()
    payload = pair.seat.start(pair, "").model_dump_json().encode()
    pair.reverse.session_id = "d" * 128
    with pytest.raises(ValueError):
        pair.owner.respond(pair.reverse, payload)
    pair.reverse.session_id = pair.session.session_id
    pair.reverse.hello.layout_id = "wrong"
    with pytest.raises(ValueError):
        pair.owner.respond(pair.reverse, payload)


def test_cursor_rejects_offset_total_version_and_partial_pages() -> None:
    pair = Pair()
    start = pair.seat.start(pair, "")
    body = b"a" * (CHUNK + 3)
    first = start.release(body, "a")
    version, total, _ = start.accept(first, 0)
    continuation = Request(ticket=start.ticket, offset=CHUNK, version=version)
    assert continuation.release(body, "b") == b""
    assert continuation.release(body[:-1], "a") == b""
    assert continuation.release(b"shorter", "a") == b""
    with pytest.raises(ValueError):
        continuation.accept(first, total)
    with pytest.raises(ValueError):
        start.accept(first[:-1], total)
    with pytest.raises(ValueError):
        start.accept(first[:48] + (MAX_REPLY + 1).to_bytes(4) + first[52:], 0)


def test_explicit_offline_member_and_unplaced_reader() -> None:
    pair = Pair()
    offline = "e" * 32
    linked = PeerReads(lambda _: pair.seat, lambda _: {OWNER: pair, offline: None})
    reads = RoomReads(pair.reader.display, pair.reader, linked)
    result = reads.listing(SCOPE)
    assert isinstance(result, RoomFrames) and result.coverage == "partial"
    assert len(result.frames) == 2
    key = result.frames[-1].frame_id
    remote = reads.inspect(key, SCOPE)
    assert isinstance(remote, FrameInspection) and remote.coverage == "partial"
    denied = PeerReads(lambda _: None, lambda _: {OWNER: pair})
    unplaced = RoomReads(pair.reader.display, pair.reader, denied)
    assert unplaced.inspect(key, SCOPE) == unplaced.inspect("absent", SCOPE)
    assert isinstance(unplaced.listing(SCOPE), OpError)
    assert pair.pages == 2


class Pipe:
    def __init__(self, session: Link) -> None:
        self.session = session
        self.inbox: asyncio.Queue[bytes] = asyncio.Queue(4)
        self.remote: Pipe

    async def send(self, payload: bytes) -> None:
        assert b"secret" not in payload
        await self.remote.inbox.put(payload)

    async def receive(self) -> bytes:
        return await self.inbox.get()


def test_frame_rpc() -> None:
    pair = Pair("public" * 25000)

    async def run() -> None:
        left, right = Pipe(pair.session), Pipe(pair.reverse)
        left.remote, right.remote = right, left
        local = FrameOwner(pair.reader.display, pair.reader.outputs)
        sender = FramePeers(local, lambda layout: [OWNER])
        receiver = FramePeers(pair.owner, lambda layout: ["a" * 32])
        reads = RoomReads(
            pair.reader.display,
            pair.reader,
            PeerReads(lambda _: pair.seat, sender.roster),
        )
        assert sender.roster("layout") == {OWNER: None}
        tasks = [
            asyncio.create_task(sender(left)),
            asyncio.create_task(receiver(right)),
        ]
        try:
            await asyncio.sleep(0)
            assert sender.roster("wrong") == {OWNER: None}
            listing = await asyncio.to_thread(reads.listing, SCOPE)
            assert isinstance(listing, RoomFrames) and listing.coverage == "complete"
            key = listing.frames[-1].frame_id
            result = await asyncio.to_thread(reads.inspect, key, SCOPE)
            assert isinstance(result, FrameInspection)
            props = result.scenes[0].elements[0].resolved_props
            assert props["content"] == "public" * 25000
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        assert sender.roster("layout") == {OWNER: None}

    asyncio.run(asyncio.wait_for(run(), 10))


def test_backpressure_and_disconnection() -> None:
    pair = Pair()

    async def run() -> None:
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(10))
        left, right = Pipe(pair.session), Pipe(pair.reverse)
        left.remote, right.remote = right, left
        sender = FrameRPC(left, pair.owner)
        task = asyncio.create_task(sender.run())
        reads: list[asyncio.Task[bytes]] = []
        try:
            for _ in range(8):
                read = asyncio.to_thread(sender.request, b"x", current=lambda: True)
                reads.append(asyncio.create_task(read))
                await right.receive()
            with pytest.raises(BlockingIOError):
                await asyncio.to_thread(sender.request, b"busy", current=lambda: True)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        outcomes = await asyncio.gather(*reads, return_exceptions=True)
        assert all(isinstance(o, ConnectionError) for o in outcomes)

    asyncio.run(asyncio.wait_for(run(), 10))


def test_departure_releases_pending_slot_and_late_reply_is_ignored() -> None:
    pair = Pair()

    async def run() -> None:
        left, right = Pipe(pair.session), Pipe(pair.reverse)
        left.remote, right.remote = right, left
        sender = FrameRPC(left, pair.owner)
        reads = RoomReads(
            pair.reader.display,
            pair.reader,
            PeerReads(lambda _: pair.seat, lambda _: {OWNER: sender}),
        )
        task = asyncio.create_task(sender.run())
        try:
            old = asyncio.create_task(asyncio.to_thread(reads.listing, SCOPE))
            first = await right.receive()
            pair.reader.revision += 1
            pair.seat = pair.seat.model_copy(update={"revision": "2"})
            assert isinstance(await old, OpError)
            new = asyncio.create_task(asyncio.to_thread(reads.listing, SCOPE))
            second = await right.receive()
            for request in (first, second):
                page = pair.owner.respond(pair.reverse, request[17:])
                await right.send(b"!" + request[1:17] + page)
            listing = await new
            assert isinstance(listing, RoomFrames) and listing.coverage == "complete"
            assert len(listing.frames) == 2
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(asyncio.wait_for(run(), 10))
