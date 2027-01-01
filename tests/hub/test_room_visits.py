"""A caller's previous visit cannot resume when it returns to the same Room."""

from __future__ import annotations

from punt_lux.hub.room_visits import RoomVisits
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.scope import Scope


def test_helper_departure_invalidates_all_its_visitors_only() -> None:
    visits = RoomVisits()
    a = Scope.in_process(ConnectionId("a"))
    b = Scope.in_process(ConnectionId("b"))
    window = "pty\x1fterminal"
    held = visits.revision(a, window)
    other = visits.revision(b, "app\x1fwindow")
    visits.disconnect(ConnectionId("pty"))
    assert visits.revision(a, window) > held
    assert visits.revision(b, "app\x1fwindow") == other
