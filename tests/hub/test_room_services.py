"""Exercise the common placement authority through the services a Hub builds."""

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.room_services import RoomServices
from punt_lux.operations.room_requests import RoomRequest
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames
from tests.hub.test_room_placement import BLUE, GOLD
from tests.hub.test_room_snapshot import Resident


def test_reader_and_writer_move_together_but_old_request_stays_revoked() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    services = RoomServices(store.display)
    writers = services.writers()
    sharing = services.frames
    alice = Resident(store, "Alice")
    bob = Resident(store, "Bob")
    alice.move(BLUE)
    alice.show("report")
    bob.move(BLUE)
    ticket = services.access.begin(bob.scope)
    assert isinstance(ticket, RoomRequest)
    listing = sharing.reads.listing(bob.scope)
    assert isinstance(listing, RoomFrames)
    (report,) = [frame.frame_id for frame in listing.frames if frame.title == "report"]
    assert isinstance(sharing.reads.inspect(report, bob.scope), FrameInspection)

    bob.move(GOLD)
    placement = sharing.placement(bob.scope)
    assert placement is not None and placement.room == GOLD
    with writers.hold(bob.scope) as seat:
        assert seat is not None and seat.room_id == GOLD
        assert seat.author == placement.caller
        assert seat.layout_id == placement.layout
    denied = sharing.reads.inspect(report, bob.scope)
    assert isinstance(denied, OpError)
    assert denied == sharing.reads.inspect("missing", bob.scope)

    bob.move(BLUE)
    effects: list[str] = []
    result = ticket.commit(ticket.request_id, lambda: effects.append("stale"))
    assert isinstance(result, OpError)
    assert not effects
    assert isinstance(sharing.reads.inspect(report, bob.scope), FrameInspection)


def test_malformed_display_revokes_all_services_already_in_use() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    services = RoomServices(store.display)
    writers = services.writers()
    alice = Resident(store, "Alice")
    alice.move(BLUE)
    placement = services.frames.placement(alice.scope)
    assert placement is not None
    assert services.frames.outputs(placement.layout, BLUE) is not None
    store.display.rooms.malformed("")
    assert services.frames.outputs(placement.layout, BLUE) is None
    assert services.frames.placement(alice.scope) is None
    assert isinstance(services.access.begin(alice.scope), OpError)
    with writers.hold(alice.scope) as seat:
        assert seat is None
