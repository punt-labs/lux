"""Place an outside client's surviving window after its first lease expires."""

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.room_snapshot import PlacedFrame
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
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


@pytest.mark.parametrize("inspect", [False, True], ids=["list", "inspect"])
@pytest.mark.parametrize("placement", ["before", "after", "missing", "minimized"])
@pytest.mark.parametrize("swept", [False, True])
def test_first_frame_read_after_cli_expiry(
    placement: str, *, inspect: bool, swept: bool
) -> None:
    now = 0.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    bob = Resident(store, "Bob")
    owner = bob.scope.connection_id
    window = ConnectionScopedId.compose(owner, "anchor")
    generation = store.display.frames.generation_of(window)
    public_id = PlacedFrame(window, generation, minimized=False).public_id
    if placement == "before":
        bob.move(BLUE)
    now += 120.0
    assert owner not in store.clients.live_sessions()
    if swept:
        store.lifecycle.depart_lapsed(frozenset())
    if placement in ("after", "minimized"):
        bob.move(BLUE, minimized=placement == "minimized")
    before = store.clients.session_of(owner)
    assert (before is None) == swept
    path = f"/frames/{public_id}" if inspect else "/frames"
    result = bob.client.get(path)
    assert store.clients.session_of(owner) is before
    assert owner not in store.clients.live_sessions()
    if placement in ("missing", "minimized"):
        assert result.status_code == 404
    else:
        assert result.status_code == 200, result.text
        frame = result.json() if inspect else result.json()["frames"][0]
        assert frame["frame_id"] == public_id
