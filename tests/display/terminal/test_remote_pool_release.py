"""A replica lives exactly as long as an element names it (lifecycle I6)."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")
pytest.importorskip("imgui_bundle")

from punt_lux.display.connection.link_requests import (
    TerminalReleased,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.replies import ReplyCodec, SuccessReply
from tests.display.connection.connection_harness import HUB, terminal_requests


def _pool() -> tuple[RemotePool, Handoff]:
    handoff = Handoff.detached()
    pool = RemotePool(handoff, HUB)
    pool.wear("dark")
    terminal_requests(handoff)
    return pool, handoff


def _sent(posted: tuple[object, ...]) -> list[Frame]:
    return [o.frame for o in posted if isinstance(o, TerminalSend)]


def _attached_pool() -> tuple[RemotePool, Handoff]:
    """A pool whose hello was accepted, so attaches go out at once."""
    pool, handoff = _pool()
    pool._requests._ready = True
    pool._link.up()
    return pool, handoff


def test_retain_only_closes_and_forgets_unnamed_replicas() -> None:
    pool, _ = _pool()
    kept, gone = pool.get("kept"), pool.get("gone")
    pool.retain_only({"kept"})
    assert gone.phase is RemotePhase.CLOSED
    assert pool.get("kept") is kept


def test_readded_name_gets_a_fresh_replica() -> None:
    pool, _ = _pool()
    first = pool.get("t1")
    pool.retain_only(set())
    second = pool.get("t1")
    assert second is not first
    assert second.phase is RemotePhase.CONNECTING


def test_failed_replica_stays_on_screen_while_its_element_is_present() -> None:
    pool, _ = _pool()
    session = pool.get("t1")
    session.fail("unknown session")
    pool.retain_only({"t1"})
    assert pool.get("t1") is session
    assert session.phase is RemotePhase.FAILED


def test_release_closes_the_daemon_channel() -> None:
    pool, _, sent = _released_pool_with_a_live_peer()
    assert Frame(7, FrameKind.CLOSE, b"") in sent
    assert 7 not in pool._channels


def _released_pool_with_a_live_peer() -> tuple[RemotePool, RemoteSession, list[Frame]]:
    pool, handoff = _pool()
    gone, live = pool.get("gone"), pool.get("live")
    gone._channel, live._channel = 7, 8
    pool._channels[7], pool._channels[8] = gone, live
    terminal_requests(handoff)
    pool.retain_only({"live"})
    return pool, live, _sent(terminal_requests(handoff))


@pytest.mark.parametrize("kind", [FrameKind.DATA, FrameKind.SNAPSHOT, FrameKind.CLOSE])
def test_a_late_frame_for_a_released_channel_spares_other_terminals(
    kind: FrameKind,
) -> None:
    pool, live, _ = _released_pool_with_a_live_peer()
    pool._receive(Frame(7, kind, b""))
    assert pool._channels.get(8) is live
    assert live.phase is not RemotePhase.DISCONNECTED


def test_a_late_attach_reply_for_a_released_replica_closes_its_channel() -> None:
    pool, handoff = _attached_pool()
    session = pool.get("gone")
    request_id = next(iter(pool._requests._pending))
    pool.get("live")
    pool.retain_only({"live"})
    terminal_requests(handoff)
    reply = ReplyCodec.encode(SuccessReply(request_id, {"channel": 9}))
    pool._receive(Frame(0, FrameKind.DATA, reply))
    assert session.phase is RemotePhase.CLOSED
    assert Frame(9, FrameKind.CLOSE, b"") in _sent(terminal_requests(handoff))
    assert 9 not in pool._channels


def test_releasing_the_last_terminal_releases_the_idle_connection() -> None:
    """With no replica left, the socket closes: the daemon frees every viewer."""
    pool, handoff = _attached_pool()
    session = pool.get("t1")
    session._channel = 7
    pool._channels[7] = session
    terminal_requests(handoff)
    pool.retain_only(set())
    assert TerminalReleased() in terminal_requests(handoff)
    assert not pool._released
    assert not pool._requests.ready


def test_releasing_the_last_terminal_with_an_unsent_attach_asks_for_nothing() -> None:
    """Model trace O: ReplicaAsk, ReleaseAsked, FinalPump must not bind a viewer."""
    pool, handoff = _pool()
    pool.get("t1")
    pool.retain_only(set())
    pool.pump_frame()
    assert terminal_requests(handoff) == (
        TerminalWanted(1),
        TerminalReleased(),
        TerminalWanted(2, has_replicas=False),
    )


def test_a_name_reopened_before_its_cancelled_reply_waits_for_it() -> None:
    """Model trace F: the reopened attach is held until the old reply is read."""
    pool, handoff = _attached_pool()
    pool.get("other")
    pool.get("n")
    old_id = max(pool._requests._pending)
    pool.retain_only({"other"})
    reopened = pool.get("n")
    queued = _sent(terminal_requests(handoff))
    assert len([f for f in queued if b'"session":"n"' in f.payload]) == 1
    reply = ReplyCodec.encode(SuccessReply(old_id, {"channel": 9}))
    pool._receive(Frame(0, FrameKind.DATA, reply))
    for session in pool._requests.due():
        pool._attach(session)
    queued = _sent(terminal_requests(handoff))
    assert len([f for f in queued if b'"session":"n"' in f.payload]) == 1
    assert reopened.phase is RemotePhase.CONNECTING


def test_data_behind_a_late_attach_reply_spares_other_terminals() -> None:
    pool, _ = _attached_pool()
    pool.get("gone")
    request_id = next(iter(pool._requests._pending))
    live = pool.get("live")
    live._channel = 8
    pool._channels[8] = live
    pool.retain_only({"live"})
    reply = ReplyCodec.encode(SuccessReply(request_id, {"channel": 9}))
    pool._receive(Frame(0, FrameKind.DATA, reply))
    pool._receive(Frame(9, FrameKind.SNAPSHOT, b""))
    pool._receive(Frame(9, FrameKind.DATA, b""))
    assert pool._channels.get(8) is live
    assert live.phase is not RemotePhase.DISCONNECTED


def test_input_typed_on_the_last_terminal_is_posted_before_the_release() -> None:
    """Closing the idle connection must not discard keystrokes."""
    pool, handoff = _pool()
    session = pool.get("t1")
    session._channel = 7
    pool._channels[7] = session
    terminal_requests(handoff)
    pool.send(Frame(7, FrameKind.DATA, b"echo hi\r"))
    pool.retain_only(set())
    posted = terminal_requests(handoff)
    assert posted[0] == TerminalSend(Frame(7, FrameKind.DATA, b"echo hi\r"))
    assert posted[-2:] == (
        TerminalReleased(),
        TerminalWanted(2, has_replicas=False),
    )
