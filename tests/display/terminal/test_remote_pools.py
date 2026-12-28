"""RemotePools keeps a Hub's pool only while it shows a terminal or its Hub stays."""

from __future__ import annotations

import pytest

pytest.importorskip("imgui_bundle")

from punt_lux.display.connection.link_arrivals import (
    HubTerminalArrival,
    TerminalArrival,
    TerminalDeparted,
    TerminalDown,
    TerminalFrames,
    TerminalOffered,
    TerminalUp,
)
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

_HUB = HubId("okinos", 1)
_TERMINAL = HubScopedKey(_HUB, "ta1")


def _apply(pools: RemotePools, arrival: TerminalArrival) -> None:
    pools.apply(HubTerminalArrival(_HUB, arrival))


@pytest.mark.parametrize(
    "late",
    [
        TerminalUp(1),
        TerminalFrames(1, ()),
        TerminalDown(1, "gone"),
        TerminalDeparted(),
    ],
)
def test_a_late_arrival_makes_no_pool(late: TerminalArrival) -> None:
    pools = RemotePools(Handoff.detached())

    _apply(pools, late)

    assert not pools._pools


def test_a_departed_hubs_empty_pool_is_retired_and_released() -> None:
    handoff = Handoff.detached()
    pools = RemotePools(handoff)
    pools.wear("dark")
    _apply(pools, TerminalOffered())
    handoff.outbox.drain()

    _apply(pools, TerminalDeparted())

    assert not pools._pools
    assert len(handoff.outbox.drain()) == 1


def test_a_departed_hubs_pool_stays_while_it_shows_a_terminal() -> None:
    pools = RemotePools(Handoff.detached())
    session = pools.get(_TERMINAL)

    _apply(pools, TerminalDeparted())

    assert pools.get(_TERMINAL) is session


def test_a_new_pool_ignores_what_was_addressed_to_the_retired_one() -> None:
    pools = RemotePools(Handoff.detached())
    pools.wear("dark")
    retired = pools.of(_HUB)
    old = retired._link._link_id
    _apply(pools, TerminalDeparted())
    session = pools.get(_TERMINAL)

    _apply(pools, TerminalDown(old, "stale news"))

    assert "stale news" not in session.status
