"""HubSeats -- only a Hub's own seat makes one process its restart."""

from __future__ import annotations

from punt_lux.display.replica.hub_seats import HubSeats
from punt_lux.wire.model.identity import HubId

_EARLIER = HubId("hub.example.com", 1)
_LATER = HubId("hub.example.com", 2)


def test_the_same_seat_on_the_same_host_is_a_restart() -> None:
    seats = HubSeats()
    seats.note(_EARLIER, "a")
    seats.note(_LATER, "a")

    assert seats.is_restart(_EARLIER, _LATER)
    assert not seats.is_restart(_LATER, _LATER)


def test_two_hubs_on_one_host_are_not_each_others_restart() -> None:
    seats = HubSeats()
    seats.note(_EARLIER, "a")
    seats.note(_LATER, "b")

    assert not seats.is_restart(_EARLIER, _LATER)


def test_an_undeclared_seat_matches_nothing() -> None:
    seats = HubSeats()
    seats.note(_EARLIER, "")
    seats.note(_LATER, "")

    assert not seats.is_restart(_EARLIER, _LATER)
    assert not HubSeats().is_restart(_EARLIER, _LATER)
