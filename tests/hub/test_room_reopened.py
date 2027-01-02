"""Do not inherit a departed window's Room from a pending blank repaint."""

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from tests.hub.test_room_placement import BLUE, GOLD
from tests.hub.test_room_snapshot import Resident


def test_reopened_frame_uses_the_new_creators_current_room() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    alice = Resident(store, "Alice")
    bob = Resident(store, "Bob")
    bob.move(BLUE)
    alice.move(BLUE)
    alice.show("daily")
    assert "daily" in bob.client.get("/frames").text
    assert alice.client.delete("/scenes/daily").is_success
    alice.move(GOLD)
    response = alice.client.put(
        "/scenes/report",
        json={
            "scene_id": "report",
            "frame": {"frame_id": "daily"},
            "elements": [{"kind": "text", "id": "new", "content": "Gold only"}],
        },
    )
    assert response.is_success
    assert "report" not in bob.client.get("/frames").text
    assert "report" in alice.client.get("/frames").text
