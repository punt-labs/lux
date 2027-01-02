"""Check the Hub's inventory polling interval and reconnect reads."""

from unittest.mock import patch

from punt_lux.hub.connection_inventory import ConnectionInventory
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId


def test_idle_checks_are_throttled_but_reconnect_reads_are_fresh() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    inventory = ConnectionInventory(store.clients, store.display)
    assert inventory.read() == ()
    with patch("punt_lux.hub.connection_inventory.time") as clock:
        clock.monotonic.return_value = 10.0
        assert not inventory.changed()
        store.lifecycle.arrive(ConnectionId("first"), UNOBSERVED)
        clock.monotonic.return_value = 10.99
        assert not inventory.changed()
        clock.monotonic.return_value = 11.0
        assert inventory.changed()
        assert len(inventory.read()) == 1
        store.lifecycle.arrive(ConnectionId("second"), UNOBSERVED)
        assert len(inventory.read()) == 2
        clock.monotonic.return_value = 12.0
        assert not inventory.changed()
