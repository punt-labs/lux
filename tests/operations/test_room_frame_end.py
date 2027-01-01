"""A remembered management ID cannot outlive the caller's Room access."""

from urllib.parse import quote

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from tests.hub.test_room_placement import BLUE, GOLD
from tests.hub.test_room_snapshot import Resident


@pytest.mark.parametrize("change", ["caller", "dock", "output"])
def test_foreign_end_requires_current_shared_room(change: str) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    alice, bob = Resident(store, "Alice"), Resident(store, "Bob")
    alice.move(BLUE)
    bob.move(BLUE)
    bob.show("results")
    frame = ConnectionScopedId.compose(bob.scope.connection_id, "results")
    end = f"/display/frames/{quote(frame)}/end"
    assert "results" in alice.client.get("/frames").text
    if change == "output":
        bob.move(GOLD, "results")
    elif change == "dock":
        alice.move(BLUE, minimized=True)
    else:
        alice.move(GOLD)
    denied = alice.client.post(end)
    assert denied.status_code == 404, denied.text
    assert denied.content == alice.client.post("/display/frames/missing/end").content
    assert store.display.frames.has_content(frame)
    alice.move(GOLD if change == "output" else BLUE)
    assert alice.client.post(end).is_success
    assert not store.display.frames.has_content(frame)


def test_owner_can_retire_own_output_after_moving() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    owner = Resident(store, "Bob")
    owner.move(BLUE)
    owner.show("results")
    owner.move(GOLD)
    assert owner.client.post("/display/frames/results/end").is_success
