"""CrossHostLeg: the cross-host listener is pumped once per pass, and fails closed."""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.arrivals import ClientIdentified
from punt_lux.display.connection.cross_host_leg import CrossHostLeg
from punt_lux.display.connection.no_cross_host_leg import NoCrossHostLeg
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.wire.model import ConnectMessage, ReadyMessage, recv_message, send_message
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY
from tests.display.connection.connection_harness import ServedDisplay, wait_for

if TYPE_CHECKING:
    from collections.abc import Sequence


@final
class _FakeCrossHost:
    """Records the pumping, and hands back a preloaded ready list once."""

    _ready: list[socket.socket]
    accept_calls: int
    shutdown_calls: int

    def __new__(cls, ready: Sequence[socket.socket] = ()) -> Self:
        self = super().__new__(cls)
        self._ready = list(ready)
        self.accept_calls = 0
        self.shutdown_calls = 0
        return self

    def accept_pending(self) -> None:
        self.accept_calls += 1

    def pump_ready(self) -> list[socket.socket]:
        out, self._ready = self._ready, []
        return out

    def shutdown(self) -> None:
        self.shutdown_calls += 1


class TestTheLeg:
    def test_one_pump_accepts_exactly_once(self) -> None:
        fake = _FakeCrossHost()

        CrossHostLeg(fake).pump()

        assert fake.accept_calls == 1

    def test_a_verified_socket_comes_back_non_blocking(self) -> None:
        left, right = socket.socketpair()
        try:
            (ready,) = CrossHostLeg(_FakeCrossHost([left])).pump()

            assert ready.getblocking() is False
        finally:
            left.close()
            right.close()

    def test_shutdown_closes_the_listener(self) -> None:
        fake = _FakeCrossHost()

        CrossHostLeg(fake).shutdown()

        assert fake.shutdown_calls == 1

    def test_without_a_listener_nothing_is_pumped_and_the_loop_may_sleep_forever(
        self,
    ) -> None:
        leg = NoCrossHostLeg()

        assert (leg.pump(), leg.wait_seconds) == ((), float("inf"))


class TestServedByTheConnectionThread:
    def test_a_verified_socket_is_admitted_and_greeted(self) -> None:
        left, right = socket.socketpair()
        handler = PeerHandler.standard(DisplayLog())
        try:
            with ServedDisplay(handler, cross_host=_FakeCrossHost([left])):
                greeting = recv_message(right, DISPLAY_VOCABULARY, timeout=3.0)

            assert isinstance(greeting, ReadyMessage)
        finally:
            right.close()

    def test_a_connect_from_the_promoted_peer_identifies_it_as_any_other(self) -> None:
        left, right = socket.socketpair()
        handler = PeerHandler.standard(DisplayLog())
        try:
            with ServedDisplay(handler, cross_host=_FakeCrossHost([left])) as server:
                assert isinstance(
                    recv_message(right, DISPLAY_VOCABULARY, timeout=3.0), ReadyMessage
                )
                hub = HubId.stub().wire_token
                send_message(
                    right, ConnectMessage(name="hub", kind="hub", hub_id=hub), 1
                )

                arrivals = wait_for(server, 1)

            assert [type(a) for a in arrivals] == [ClientIdentified]
        finally:
            right.close()
