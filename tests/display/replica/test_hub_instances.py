"""HubInstances -- only a Hub's own instance ID makes one process its restart."""

from __future__ import annotations

from punt_lux.display.replica.hub_instances import HubInstances
from punt_lux.wire.model.identity import HubId

_EARLIER = HubId("hub.example.com", 1)
_LATER = HubId("hub.example.com", 2)


def test_the_same_id_on_the_same_host_is_a_restart() -> None:
    instances = HubInstances()
    instances.note(_EARLIER, "a")
    instances.note(_LATER, "a")

    assert instances.is_restart(_EARLIER, _LATER)
    assert not instances.is_restart(_LATER, _LATER)


def test_two_hubs_on_one_host_are_not_each_others_restart() -> None:
    instances = HubInstances()
    instances.note(_EARLIER, "a")
    instances.note(_LATER, "b")

    assert not instances.is_restart(_EARLIER, _LATER)


def test_an_undeclared_id_matches_nothing() -> None:
    instances = HubInstances()
    instances.note(_EARLIER, "")
    instances.note(_LATER, "")

    assert not instances.is_restart(_EARLIER, _LATER)
    assert not HubInstances().is_restart(_EARLIER, _LATER)
