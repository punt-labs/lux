"""Place an outside client's surviving window after its first lease expires."""

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from tests.hub.test_room_placement import BLUE
from tests.hub.test_room_snapshot import Resident


def test_explicit_choice_is_available_only_after_the_client_returns() -> None:
    now = 0.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    bob = Resident(store, "Bob")
    now = 120.0
    bob.move(BLUE)
    assert store.display.rooms.snapshot(bob.scope) is None
    assert bob.client.get("/room").json()["room_id"] == BLUE
    assert bob.client.get("/frames").is_success
