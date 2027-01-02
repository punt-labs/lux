"""ConnectionThread: serves every client at once, with no help from the render side."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from punt_lux.display.connection import Reply
from punt_lux.display.connection.arrivals import (
    ClientDeparted,
    ClientIdentified,
    ConnectionsFailed,
    ManifestArrived,
)
from punt_lux.display.connection.delivery_report import DeliveryReport
from punt_lux.display.connection.outbound import Interaction
from punt_lux.wire.model import (
    ConnectMessage,
    HubManifestMessage,
    PingMessage,
    PongMessage,
    ReadyMessage,
    RemoteEventHandlerInvocation,
    encode_message,
)
from tests.display.connection.connection_harness import (
    BAD_DEPARTURE_NAME,
    BOOM_NAME,
    CRASH_NAME,
    EXPLODING_HUB,
    HUB,
    TAKEOVER_NAME,
    Peer,
    RecordingHandler,
    ServedDisplay,
    wait_for,
)

_FAST = 0.5


def _connect(name: str = "peer") -> ConnectMessage:
    return ConnectMessage(name=name, kind="hub", hub_id=HUB.wire_token)


def _identify(server: ServedDisplay[RecordingHandler], peer: Peer) -> ClientIdentified:
    assert isinstance(peer.receive(), ReadyMessage)
    peer.send(_connect())
    (arrival,) = wait_for(server, 1)
    assert isinstance(arrival, ClientIdentified)
    return arrival


def _outcomes(
    server: ServedDisplay[RecordingHandler], count: int, timeout: float = 3.0
) -> dict[int, str]:
    """Collect delivery outcomes by key until ``count`` are in or ``timeout`` passes."""
    got: dict[int, str] = {}
    seen = 0
    deadline = time.monotonic() + timeout
    while len(got) < count and time.monotonic() < deadline:
        for arrival in wait_for(server, 1, 0.05):
            if isinstance(arrival, DeliveryReport):
                for outcome in arrival.outcomes:
                    got[outcome.key] = outcome.delivery
                    seen += 1
    assert seen == len(got), "an interaction was reported more than once"
    return got


def _server() -> ServedDisplay[RecordingHandler]:
    return ServedDisplay(RecordingHandler())


class TestAcceptAndReady:
    def test_a_dial_gets_ready_with_nothing_draining_the_inbox(self) -> None:
        with _server() as server:
            assert isinstance(server.dial().receive(_FAST), ReadyMessage)

    def test_every_queued_dial_gets_ready(self) -> None:
        with _server() as server:
            peers = [server.dial() for _ in range(8)]
            assert [type(p.receive(_FAST)) for p in peers] == [ReadyMessage] * 8

    def test_ready_arrives_before_the_peer_says_anything(self) -> None:
        with _server() as server:
            peer = server.dial()
            assert isinstance(peer.receive(_FAST), ReadyMessage)


class TestReadAndIdentify:
    def test_a_connect_is_decoded_and_identified(self) -> None:
        with _server() as server:
            arrival = _identify(server, server.dial())
        assert arrival.hub == HUB

    def test_arrivals_keep_the_order_the_peer_sent(self) -> None:
        with _server() as server:
            peer = server.dial()
            _identify(server, peer)
            for ids in (("a",), ("b",), ("c",)):
                peer.send(HubManifestMessage(scene_ids=ids))
            got = wait_for(server, 3)
        assert [a.scene_ids for a in got if isinstance(a, ManifestArrived)] == [
            frozenset({"a"}),
            frozenset({"b"}),
            frozenset({"c"}),
        ]

    def test_a_frame_split_across_sends_is_reassembled(self) -> None:
        frame = encode_message(PingMessage(ts=6.0), 1)
        with _server() as server:
            peer = server.dial()
            peer.receive()
            peer.socket.sendall(frame[:3])
            time.sleep(0.05)
            peer.socket.sendall(frame[3:])
            reply = peer.receive(_FAST)
        assert isinstance(reply, PongMessage)
        assert reply.ts == 6.0

    def test_each_client_has_its_own_generation(self) -> None:
        with _server() as server:
            first, second = server.dial(), server.dial()
            a = _identify(server, first)
            b = _identify(server, second)
        assert a.generation != b.generation

    def test_the_handler_runs_only_on_the_connection_thread(self) -> None:
        handler = RecordingHandler()
        with ServedDisplay(handler) as server:
            _identify(server, server.dial())
        assert threading.get_ident() not in handler.threads
        assert len(handler.threads) == 1


class TestAnswersWithoutTheRenderSide:
    def test_a_ping_is_ponged_while_nothing_drains(self) -> None:
        with _server() as server:
            peer = server.dial()
            peer.receive()
            peer.send(PingMessage(ts=12.5))
            reply = peer.receive(_FAST)
        assert isinstance(reply, PongMessage)
        assert reply.ts == 12.5

    def test_pongs_continue_while_a_thousand_arrivals_sit_in_the_inbox(self) -> None:
        with _server() as server:
            peer = server.dial()
            peer.receive()
            for _ in range(1000):
                peer.send(HubManifestMessage(scene_ids=("s",)))
            peer.send(PingMessage(ts=1.0))
            assert isinstance(peer.receive(_FAST), PongMessage)
            assert len(wait_for(server, 1000)) == 1000


class TestReplies:
    def test_a_reply_reaches_the_client_it_names(self) -> None:
        with _server() as server:
            peer = server.dial()
            arrival = _identify(server, peer)
            server.thread.outbox.post(Reply(arrival.generation, PongMessage(ts=3.0)))
            reply = peer.receive(_FAST)
        assert isinstance(reply, PongMessage)
        assert reply.ts == 3.0

    def test_a_reply_for_an_ended_generation_never_reaches_a_new_client(self) -> None:
        with _server() as server:
            old = server.dial()
            ended = _identify(server, old)
            old.close()
            departed = wait_for(server, 1)
            assert isinstance(departed[0], ClientDeparted)
            newer = server.dial()  # the kernel is free to reuse the old fd number
            assert isinstance(newer.receive(_FAST), ReadyMessage)
            server.thread.outbox.post(Reply(ended.generation, PongMessage(ts=9.0)))
            assert newer.receive(0.3) is None
            newer.send(PingMessage(ts=2.0))
            follow = newer.receive(_FAST)
        assert isinstance(follow, PongMessage)
        assert follow.ts == 2.0

    def test_a_departure_carries_the_same_generation_that_identified(self) -> None:
        with _server() as server:
            peer = server.dial()
            arrival = _identify(server, peer)
            peer.close()
            (gone,) = wait_for(server, 1)
        assert isinstance(gone, ClientDeparted)
        assert gone.generation == arrival.generation


class TestPreemption:
    def test_a_decision_that_ends_a_client_closes_it_before_its_arrivals_post(
        self,
    ) -> None:
        with _server() as server:
            stale = server.dial()
            first = _identify(server, stale)
            fresh = server.dial()
            fresh.receive()
            fresh.send(_connect(TAKEOVER_NAME))
            arrivals = wait_for(server, 2)
            assert stale.is_closed_by_display(_FAST)
        assert [type(a) for a in arrivals] == [ClientDeparted, ClientIdentified]
        assert isinstance(arrivals[0], ClientDeparted)
        assert arrivals[0].generation == first.generation


class TestInteractions:
    def _click(self) -> RemoteEventHandlerInvocation:
        return RemoteEventHandlerInvocation(element_id="b1", action="click")

    def test_an_interaction_goes_to_the_client_declaring_its_hub(self) -> None:
        with _server() as server:
            peer = server.dial()
            _identify(server, peer)
            server.thread.outbox.post(Interaction(1, HUB.wire_token, self._click()))
            got = peer.receive(_FAST)
        assert isinstance(got, RemoteEventHandlerInvocation)
        assert got.element_id == "b1"

    def test_a_delivered_interaction_is_reported_sent(self) -> None:
        with _server() as server:
            peer = server.dial()
            _identify(server, peer)
            server.thread.outbox.post(Interaction(1, HUB.wire_token, self._click()))
            peer.receive(_FAST)
            report = _outcomes(server, 1)
        assert report == {1: "sent"}

    def test_an_interaction_for_an_unknown_hub_is_deferred_and_the_thread_lives(
        self,
    ) -> None:
        with _server() as server:
            peer = server.dial()
            _identify(server, peer)
            server.thread.outbox.post(Interaction(1, "elsewhere:1", self._click()))
            assert peer.receive(0.3) is None
            report = _outcomes(server, 1)
            peer.send(PingMessage(ts=4.0))
            assert isinstance(peer.receive(_FAST), PongMessage)
        assert report == {1: "deferred"}

    def test_an_interaction_naming_no_hub_is_dropped(self) -> None:
        with _server() as server:
            peer = server.dial()
            _identify(server, peer)
            server.thread.outbox.post(Interaction(2, None, self._click()))
            report = _outcomes(server, 1)
        assert report == {2: "dropped"}

    def test_every_interaction_offered_to_a_client_that_never_reads_is_reported_once(
        self,
    ) -> None:
        bulk = RemoteEventHandlerInvocation(
            element_id="x", action="click", value="v" * 60000
        )
        keys = range(1, 701)
        with _server() as server:
            stuck = server.dial()
            _identify(server, stuck)
            for key in keys:
                server.thread.outbox.post(Interaction(key, HUB.wire_token, bulk))
            reported = _outcomes(server, len(keys), timeout=8.0)
        assert set(reported) == set(keys)
        assert {"refused", "deferred"} <= set(reported.values())


class TestIsolation:
    def test_a_peer_that_never_reads_does_not_stall_another(self) -> None:
        bulk = RemoteEventHandlerInvocation(
            element_id="x", action="click", value="v" * 60000
        )
        with _server() as server:
            stuck, live = server.dial(), server.dial()
            stuck_gen = _identify(server, stuck)
            _identify(server, live)
            for _ in range(200):
                server.thread.outbox.post(Reply(stuck_gen.generation, bulk))
            worst = 0.0
            for n in range(20):
                started = time.monotonic()
                live.send(PingMessage(ts=float(n)))
                assert isinstance(live.receive(_FAST), PongMessage)
                worst = max(worst, time.monotonic() - started)
            assert worst < _FAST

    def test_a_peer_that_never_reads_is_severed_and_reported_departed(self) -> None:
        bulk = RemoteEventHandlerInvocation(
            element_id="x", action="click", value="v" * 60000
        )
        with _server() as server:
            stuck = server.dial()
            arrival = _identify(server, stuck)
            for _ in range(200):
                server.thread.outbox.post(Reply(arrival.generation, bulk))
            gone = wait_for(server, 1, 5.0)
            assert [type(a) for a in gone] == [ClientDeparted]
            assert stuck.is_closed_by_display()

    def test_a_frame_out_of_order_ends_only_that_connection(self) -> None:
        with _server() as server:
            bad, good = server.dial(), server.dial()
            bad.receive()
            bad.socket.sendall(encode_message(PingMessage(ts=1.0), 9))
            assert bad.is_closed_by_display()
            good.receive()
            good.send(PingMessage(ts=1.0))
            assert isinstance(good.receive(_FAST), PongMessage)


_CHILD_HIGH_LISTENER = """
import resource
from tests.display.connection.connection_harness import (
    RecordingHandler,
    ServedDisplay,
)
from punt_lux.wire.model import PingMessage

floor = 1100
soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
if soft < floor + 100:
    resource.setrlimit(resource.RLIMIT_NOFILE, (floor + 100, hard))
with ServedDisplay(RecordingHandler(), min_listener_fd=floor) as server:
    assert server.listener.fileno() >= floor
    peer = server.dial()
    ready = peer.receive(1.0)
    peer.send(PingMessage(ts=9.0))
    pong = peer.receive(1.0)
    print(type(ready).__name__, type(pong).__name__)
"""


class TestManyDescriptors:
    """Run in a child process: a descriptor table grown past 1024 would leak into
    every later test of this process."""

    def test_a_listener_past_descriptor_one_thousand_is_served(self) -> None:
        done = subprocess.run(
            [sys.executable, "-c", _CHILD_HIGH_LISTENER],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            cwd=Path(__file__).resolve().parents[3],
            env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        )
        assert (done.returncode, done.stdout.strip()) == (
            0,
            "ReadyMessage PongMessage",
        ), done.stderr


@pytest.fixture
def thread_crashes(monkeypatch: pytest.MonkeyPatch) -> list[BaseException]:
    """Collect what the connection thread lets escape instead of printing it."""
    crashes: list[BaseException] = []

    def record(args: threading.ExceptHookArgs) -> None:
        if args.exc_value is not None:
            crashes.append(args.exc_value)

    monkeypatch.setattr(threading, "excepthook", record)
    return crashes


def _failure_of(server: ServedDisplay[RecordingHandler]) -> ConnectionsFailed:
    """Wait for the arrival that says the connection thread ended on a failure."""
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        for arrival in server.thread.inbox.drain():
            if isinstance(arrival, ConnectionsFailed):
                return arrival
        time.sleep(0.005)
    pytest.fail("the connection thread never reported a failure")


def _has_ended(server: ServedDisplay[RecordingHandler]) -> bool:
    """Wait for the thread to end: it reports and closes its clients just before."""
    deadline = time.monotonic() + 3.0
    while server.thread.is_alive and time.monotonic() < deadline:
        time.sleep(0.005)
    return not server.thread.is_alive


class TestAnyUnexpectedExceptionEndsTheDisplay:
    def test_a_plain_exception_in_a_pass_ends_the_thread_and_every_client(
        self, thread_crashes: list[BaseException]
    ) -> None:
        with _server() as server:
            bad, other = server.dial(), server.dial()
            bad.receive()
            other.receive()
            bad.send(ConnectMessage(name=CRASH_NAME, kind="hub", hub_id="x:1"))
            failed = _failure_of(server)
            assert type(failed.error) is RuntimeError
            assert other.is_closed_by_display()
            assert _has_ended(server)
        assert thread_crashes == [failed.error]

    def test_a_failing_outbound_item_ends_the_thread(
        self, thread_crashes: list[BaseException]
    ) -> None:
        click = RemoteEventHandlerInvocation(element_id="b1", action="click")
        with _server() as server:
            peer = server.dial()
            _identify(server, peer)
            server.thread.outbox.post(Interaction(1, EXPLODING_HUB, click))
            assert type(_failure_of(server).error) is RuntimeError
            assert _has_ended(server)

    def test_a_failing_departure_report_ends_the_thread(
        self, thread_crashes: list[BaseException]
    ) -> None:
        with _server() as server:
            peer = server.dial()
            peer.receive()
            peer.send(ConnectMessage(name=BAD_DEPARTURE_NAME, kind="hub", hub_id="x:1"))
            (identified,) = wait_for(server, 1)
            assert isinstance(identified, ClientIdentified)
            peer.close()
            assert type(_failure_of(server).error) is RuntimeError
            assert _has_ended(server)


class TestWake:
    def test_the_first_arrival_wakes_the_render_loop_from_the_connection_thread(
        self,
    ) -> None:
        woken: list[int] = []
        with _server() as server:
            server.gate.open(lambda: woken.append(threading.get_ident()))
            peer = server.dial()
            _identify(server, peer)
        assert woken and threading.get_ident() not in woken


class TestLifecycle:
    def test_stop_returns_true_and_closes_clients(self) -> None:
        with _server() as server:
            peer = server.dial()
            _identify(server, peer)
            assert server.thread.stop()
            assert peer.is_closed_by_display()
            assert not server.thread.is_alive

    def test_stop_closes_the_wake_gate_first(self) -> None:
        with _server() as server:
            server.gate.open(lambda: None)
            server.thread.stop()
            assert not server.gate.is_open

    def test_stop_leaves_the_listener_to_its_owner(self) -> None:
        with _server() as server:
            server.thread.stop()
            assert server.listener.fileno() != -1

    def test_the_thread_is_a_named_daemon(self) -> None:
        with _server():
            names = {t.name: t.daemon for t in threading.enumerate()}
        assert names["lux-display-connections"] is True

    def test_a_defect_posts_connections_failed_and_ends_the_thread(
        self, thread_crashes: list[BaseException]
    ) -> None:
        with _server() as server:
            bad, other = server.dial(), server.dial()
            bad.receive()
            other.receive()
            bad.send(ConnectMessage(name=BOOM_NAME, kind="hub", hub_id="x:1"))
            got = wait_for(server, 1)
            assert isinstance(got[0], ConnectionsFailed)
            assert other.is_closed_by_display()
            assert not server.thread.is_alive
