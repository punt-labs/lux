"""Frame lifetimes and placement must still match at delivery."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.operations.public_scene import PublicScene
from punt_lux.operations.room_access import PlacedFrame, RoomAccess
from punt_lux.operations.room_reads import RoomReads
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError
from tests.rest._fakes import DEFAULT_CONNECTION, make_client

if TYPE_CHECKING:
    from collections.abc import Callable


class Delivery:
    def __init__(self, placed: PlacedFrame, transition: Callable[[], None]) -> None:
        self.placed = placed
        self.transition = transition
        self.count = 0

    def snapshot(self, scope: Scope) -> RoomAccess:
        assert scope.connection_id == DEFAULT_CONNECTION
        self.count += 1
        if self.count == 2:
            self.transition()
        return RoomAccess("seat-1", (self.placed,))


@pytest.mark.parametrize("listing", [True, False])
def test_expired_before_delivery(listing: bool) -> None:
    now = 0.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    client = make_client(factory=store)
    body = {
        "scene_id": "one",
        "frame": {"ttl_seconds": 5},
        "elements": [{"kind": "text", "id": "t", "content": "private"}],
    }
    assert client.put("/scenes/one", json=body).is_success
    key = ConnectionScopedId.compose(DEFAULT_CONNECTION, "one")
    frame = PlacedFrame(key, store.display.frames.generation_of(key), False)

    def expire() -> None:
        nonlocal now
        now = 6

    reads = RoomReads(store.display, Delivery(frame, expire))
    scope = Scope.in_process(DEFAULT_CONNECTION)
    result = reads.listing(scope) if listing else reads.inspect(frame.public_id, scope)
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
    key = ConnectionScopedId.compose(DEFAULT_CONNECTION, "one")
    frame = PlacedFrame(key, store.display.frames.generation_of(key), False)

    def cell(value: object) -> object:
        nonlocal now
        assert not store.display.write_lock().holds_here()
        now = 6
        return value

    monkeypatch.setattr(PublicScene, "_cell", staticmethod(cell))
    reads = RoomReads(store.display, Delivery(frame, lambda: None))
    result = reads.inspect(frame.public_id, Scope.in_process(DEFAULT_CONNECTION))
    assert now == 6
    assert result == OpError(code="not_found", reason="frame unavailable")
