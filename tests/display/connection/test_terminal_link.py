"""TerminalLink uses the stream its Hub opened and reports on what happens."""

from __future__ import annotations

import logging
import selectors
import shutil
import socket
import ssl
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from punt_lux.display.connection.link_arrivals import (
    HubTerminalArrival,
    TerminalArrival,
    TerminalDown,
    TerminalFrames,
    TerminalOffered,
    TerminalUp,
)
from punt_lux.display.connection.link_requests import (
    HubTerminalRequest,
    TerminalReleased,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.connection.terminal_link import TerminalLink
from punt_lux.display.connection.terminal_links import TerminalLinks
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.stream.frames import Frame, FrameDecoder, FrameKind
from tests.display.connection.connection_harness import (
    HUB,
    RecordingHandler,
    ServedDisplay,
    offer_daemon,
    wait_for,
)
from tests.kernel.test_tls_residue import TlsLinks

_REASON = "client speaks A, daemon speaks B"
_FRAME = Frame(0, FrameKind.DATA, b"hello")
_ABSENT = "no terminal connection from the Hub on okinos"


class _Daemon:
    """A listening Unix socket standing in for the far end of a Hub's tunnel."""

    _dir: Path
    _listener: socket.socket
    _peers: list[socket.socket]

    def __new__(cls) -> _Daemon:
        self = super().__new__(cls)
        self._dir = Path(tempfile.mkdtemp(prefix="lux-"))
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(str(self.path))
        self._listener.listen(8)
        self._peers = []
        return self

    @property
    def path(self) -> Path:
        return self._dir / "pty.sock"

    def accept(self) -> socket.socket:
        self._listener.settimeout(2.0)
        self._peers.append(self._listener.accept()[0])
        return self._peers[-1]

    def close(self) -> None:
        for peer in self._peers:
            peer.close()
        self._listener.close()
        shutil.rmtree(self._dir, ignore_errors=True)


class _Arrivals:
    """What a link posted and nobody has read yet."""

    _posted: list[TerminalArrival]

    def __new__(cls) -> _Arrivals:
        self = super().__new__(cls)
        self._posted = []
        return self

    def post(self, arrival: TerminalArrival) -> None:
        self._posted.append(arrival)

    def drain(self) -> tuple[TerminalArrival, ...]:
        drained, self._posted = tuple(self._posted), []
        return drained


@pytest.fixture
def daemon() -> Iterator[_Daemon]:
    daemon = _Daemon()
    try:
        yield daemon
    finally:
        daemon.close()


def _link(path: Path | None = None) -> tuple[TerminalLink, _Arrivals]:
    """Build a link, offered a stream to ``path`` when one is given."""
    arrivals = _Arrivals()
    link = TerminalLink("okinos", arrivals.post)
    if path is not None:
        offer_daemon(link, path)
    return link, arrivals


def _serve_until(
    link: TerminalLink, arrivals: _Arrivals, count: int
) -> list[TerminalArrival]:
    seen: list[TerminalArrival] = []
    deadline = time.monotonic() + 3.0
    while len(seen) < count and time.monotonic() < deadline:
        link.serve()
        seen.extend(arrivals.drain())
        time.sleep(0.005)
    return seen


def test_an_offered_stream_is_unused_until_a_terminal_is_wanted(
    daemon: _Daemon,
) -> None:
    link, arrivals = _link(daemon.path)
    link.serve()
    assert (arrivals.drain(), link.is_connected) == ((), False)
    link.close()


def test_a_wanted_stream_is_taken_and_reported_with_the_link_id(
    daemon: _Daemon,
) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(7)
    assert _serve_until(link, arrivals, 1) == [TerminalUp(7)]
    link.close()


def test_a_posted_request_is_carried_out_by_apply(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.apply(TerminalWanted(9))
    assert _serve_until(link, arrivals, 1) == [TerminalUp(9)]
    link.apply(TerminalReleased())
    assert not link.is_connected


def test_daemon_frames_arrive_in_one_batch_tagged_with_the_link_id(
    daemon: _Daemon,
) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(7)
    _serve_until(link, arrivals, 1)
    daemon.accept().sendall(_FRAME.encode())
    assert _serve_until(link, arrivals, 1) == [TerminalFrames(7, (_FRAME,))]
    link.close()


def test_a_frame_the_render_thread_sends_reaches_the_daemon(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    peer = daemon.accept()
    link.send(_FRAME)
    link.serve()
    peer.settimeout(2.0)
    assert FrameDecoder().feed(peer.recv(4096)) == [_FRAME]
    link.close()


def test_a_closed_stream_is_reported_down_naming_the_hub(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(3)
    _serve_until(link, arrivals, 1)
    daemon.accept().close()
    reason = "closed the stream (it or its terminal daemon stopped)"
    assert _serve_until(link, arrivals, 1) == [
        TerminalDown(3, f"the Hub on okinos: {reason}")
    ]
    assert not link.is_connected


def test_a_hub_with_no_stream_is_named_once() -> None:
    link, arrivals = _link()
    link.wanted(2)
    link.serve()
    link.serve()
    assert arrivals.drain() == (TerminalDown(2, _ABSENT),)
    assert link.seconds_until_service() == float("inf")


def test_a_spare_its_hub_closed_is_not_used(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    daemon.accept().close()
    link.wanted(2)
    assert _serve_until(link, arrivals, 1) == [TerminalDown(2, _ABSENT)]


def test_a_new_stream_replaces_the_one_in_use(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    offer_daemon(link, daemon.path)
    assert arrivals.drain() == (
        TerminalDown(1, "the Hub on okinos: opened a new terminal connection"),
    )
    link.close()


def test_a_dropped_stream_closes_the_socket_and_names_the_next_link(
    daemon: _Daemon,
) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    link.dropped(2, "unexpected terminal channel", is_refusal=False)
    assert arrivals.drain() == (
        TerminalDown(2, "the Hub on okinos: unexpected terminal channel"),
    )
    assert not link.is_connected


def test_a_refusal_is_reported_with_the_daemons_words(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    link.dropped(2, _REASON, is_refusal=True)
    assert arrivals.drain() == (TerminalDown(2, _REASON),)


def test_a_stream_offered_during_a_refusals_backoff_waits(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    link.dropped(2, _REASON, is_refusal=True)
    arrivals.drain()
    offer_daemon(link, daemon.path)
    link.serve()
    assert (arrivals.drain(), link.is_connected) == ((), False)
    link.close()


def test_a_refusal_is_logged_as_a_warning_once(
    daemon: _Daemon, caplog: pytest.LogCaptureFixture
) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    with caplog.at_level(logging.DEBUG):
        for link_id in (2, 3, 4):
            _serve_until(link, arrivals, 1)
            link.dropped(link_id, _REASON, is_refusal=True)
            link._redial._retry_at = 0.0  # the long backoff has passed
            offer_daemon(link, daemon.path)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert _REASON in warnings[0].getMessage()
    link.close()


def test_a_hostile_refusal_reason_cannot_forge_a_log_line(
    daemon: _Daemon, caplog: pytest.LogCaptureFixture
) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    with caplog.at_level(logging.DEBUG):
        link.dropped(2, "a\nWARNING forged" + "z" * 5000, is_refusal=True)
    assert all("\n" not in r.getMessage() for r in caplog.records)


def test_a_repeated_disconnect_reason_is_a_warning_once(
    daemon: _Daemon, caplog: pytest.LogCaptureFixture
) -> None:
    link, arrivals = _link()
    link.wanted(1)
    with caplog.at_level(logging.DEBUG):
        for _ in range(4):
            offer_daemon(link, daemon.path)
            link._redial._retry_at = 0.0
            link.serve()
            daemon.accept().close()
            link.serve()
    arrivals.drain()
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1


def test_releasing_sends_queued_input_then_closes(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    peer = daemon.accept()
    link.send(_FRAME)
    link.released()
    peer.settimeout(2.0)
    assert FrameDecoder().feed(peer.recv(4096)) == [_FRAME]
    assert not link.is_connected


def test_a_newer_stream_closes_the_unused_one(daemon: _Daemon) -> None:
    link, _arrivals = _link(daemon.path)
    first = daemon.accept()
    offer_daemon(link, daemon.path)
    first.settimeout(2.0)
    assert first.recv(1) == b""
    link.close()


def test_closing_closes_an_unused_stream(daemon: _Daemon) -> None:
    link, _arrivals = _link(daemon.path)
    peer = daemon.accept()
    link.close()
    peer.settimeout(2.0)
    assert peer.recv(1) == b""


def test_a_reopened_link_takes_the_stream_it_held_back(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    link.released()
    offer_daemon(link, daemon.path)
    link.wanted(2)
    assert _serve_until(link, arrivals, 1) == [TerminalUp(2)]
    link.close()


def test_a_released_link_does_not_take_another_stream(daemon: _Daemon) -> None:
    link, arrivals = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, arrivals, 1)
    link.released()
    offer_daemon(link, daemon.path)
    link.serve()
    assert (arrivals.drain(), link.is_connected) == ((), False)
    link.close()


def test_each_hubs_requests_reach_only_its_own_stream(daemon: _Daemon) -> None:
    other = HubId("okinos", 9)
    with ServedDisplay(RecordingHandler()) as server:
        links = TerminalLinks(server.thread.inbox, lambda _hub: True)
        offer_daemon(links, daemon.path)
        first = daemon.accept()
        theirs = _Daemon()
        try:
            stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            stream.connect(str(theirs.path))
            links.offer(other, stream)
            second = theirs.accept()
            for hub, link_id, data in ((HUB, 1, b"here"), (other, 2, b"there")):
                links.apply(HubTerminalRequest(hub, TerminalWanted(link_id)))
                links.serve()
                frame = Frame(0, FrameKind.DATA, data)
                links.apply(HubTerminalRequest(hub, TerminalSend(frame)))
                links.serve()
            for peer, data in ((first, b"here"), (second, b"there")):
                peer.settimeout(3.0)
                received = FrameDecoder().feed(peer.recv(4096))
                assert received == [Frame(0, FrameKind.DATA, data)]
            links.close()
        finally:
            theirs.close()


def test_the_connection_thread_uses_the_offered_stream(daemon: _Daemon) -> None:
    """The render side only posts and drains: the links own the stream."""
    with ServedDisplay(RecordingHandler()) as server:
        links = TerminalLinks(server.thread.inbox, lambda _hub: True)
        offer_daemon(links, daemon.path)
        peer = daemon.accept()
        links.apply(HubTerminalRequest(HUB, TerminalWanted(5)))
        links.serve()
        links.apply(HubTerminalRequest(HUB, TerminalSend(_FRAME)))
        links.serve()
        peer.settimeout(3.0)
        assert FrameDecoder().feed(peer.recv(4096)) == [_FRAME]
        peer.sendall(_FRAME.encode())
        with selectors.DefaultSelector() as sel:
            links.watch(sel)
            assert sel.select(3.0)
        links.serve()
        assert wait_for(server, 3) == [
            HubTerminalArrival(HUB, arrival)
            for arrival in (
                TerminalOffered(),
                TerminalUp(5),
                TerminalFrames(5, (_FRAME,)),
            )
        ]
        links.close()


def test_a_dead_tls_spare_leaves_the_other_links_waiting(tmp_path: Path) -> None:
    links = TlsLinks(tmp_path)
    healthy, _ = links.pair()
    dead, _ = links.pair()
    link, _arrivals = _link()
    link.offer(dead)
    socket.socket.shutdown(dead, socket.SHUT_RDWR)

    link.serve()

    assert dead.fileno() == -1
    with pytest.raises(ssl.SSLWantReadError):
        healthy.recv(1)
    links.close()


def test_a_spare_that_fails_says_why_and_delays_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    links = TlsLinks(tmp_path)
    dead, _ = links.pair()
    link, _arrivals = _link()
    link.offer(dead)
    socket.socket.shutdown(dead, socket.SHUT_RDWR)

    link.serve()

    (record,) = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "the Hub on okinos: unused connection failed:" in record.getMessage()
    assert link.seconds_until_service() == float("inf")
    assert link._redial.seconds_until_due() == 0.0
    links.close()


def test_a_spare_its_hub_closed_says_nothing(
    daemon: _Daemon, caplog: pytest.LogCaptureFixture
) -> None:
    link, _arrivals = _link(daemon.path)
    daemon.accept().close()

    link.serve()

    assert not link.holds_stream
    assert caplog.records == []
