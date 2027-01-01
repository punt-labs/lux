"""Frame lifetimes and placement must still match at delivery."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.operations.peer_reads.projection import Projection
from punt_lux.operations.public_scene import PublicScene
from punt_lux.operations.room_reads import RoomReads
from punt_lux.wire.operations.common import OpError
from tests.hub.test_room_placement import BLUE
from tests.hub.test_room_snapshot import Resident
from tests.operations.test_public_scene import place_output
from tests.rest._fakes import make_client

if TYPE_CHECKING:
    from punt_lux.hub.room_snapshot import PlacedFrame
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.operations.room_frames import RoomFrame


@pytest.mark.parametrize("listing", [True, False])
def test_expired_before_delivery(
    listing: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 0.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    client = make_client(factory=store)
    body = {
        "scene_id": "one",
        "frame": {"ttl_seconds": 5},
        "elements": [{"kind": "text", "id": "t", "content": "private"}],
    }
    assert client.put("/scenes/one", json=body).is_success
    frame = place_output(store, "one", "one", BLUE)
    bob = Resident(store, "Bob")
    bob.move(BLUE)
    reads = RoomReads(store.display, store.display.rooms)
    scope = bob.scope
    summarize = Projection._summary

    def expire(
        self: Projection, placed: PlacedFrame, scenes: list[SceneId]
    ) -> RoomFrame:
        nonlocal now
        result = summarize(self, placed, scenes)
        if placed == frame:
            now = 6.0
        return result

    monkeypatch.setattr(Projection, "_summary", expire)
    result = reads.listing(scope) if listing else reads.inspect(frame.public_id, scope)
    assert now == 6.0
    assert result == OpError(code="not_found", reason="frame unavailable")


def test_table_expansion_releases_store_and_rechecks_expiry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 0.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    client = make_client(factory=store)
    body = {
        "scene_id": "one",
        "frame": {"ttl_seconds": 5},
        "elements": [
            {
                "kind": "table",
                "id": "results",
                "columns": ["Test"],
                "rows": [["failure"]],
            }
        ],
    }
    assert client.put("/scenes/one", json=body).is_success
    frame = place_output(store, "one", "one", BLUE)
    bob = Resident(store, "Bob")
    bob.move(BLUE)

    def cell(value: object) -> object:
        nonlocal now
        assert not store.display.write_lock().holds_here()
        now = 6
        return value

    monkeypatch.setattr(PublicScene, "_cell", staticmethod(cell))
    reads = RoomReads(store.display, store.display.rooms)
    result = reads.inspect(frame.public_id, bob.scope)
    assert now == 6
    assert result == OpError(code="not_found", reason="frame unavailable")
