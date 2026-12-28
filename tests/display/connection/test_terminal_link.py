"""TerminalLink dials the daemon, reads its frames and reports on the inbox."""

from __future__ import annotations

import logging
import shutil
import socket
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from punt_lux.display.connection.arrivals import Arrival
from punt_lux.display.connection.inbox import Inbox
from punt_lux.display.connection.link_arrivals import (
    TerminalDown,
    TerminalFrames,
    TerminalUp,
)
from punt_lux.display.connection.link_requests import (
    TerminalReleased,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.connection.terminal_link import TerminalLink
from punt_lux.display.connection.wake_gate import WakeGate
from punt_lux.wire.stream.frames import Frame, FrameDecoder, FrameKind
from tests.display.connection.connection_harness import (
    RecordingHandler,
    ServedDisplay,
    terminal_link_at,
    wait_for,
)

_REASON = "client speaks A, daemon speaks B"
_FRAME = Frame(0, FrameKind.DATA, b"hello")


class _Daemon:
    """A listening Unix socket standing in for luxd-pty."""

    _dir: Path
    _listener: socket.socket
    _peer: socket.socket | None

    def __new__(cls) -> _Daemon:
        self = super().__new__(cls)
        self._dir = Path(tempfile.mkdtemp(prefix="lux-"))
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(str(self.path))
        self._listener.listen(4)
        self._peer = None
        return self

    @property
    def path(self) -> Path:
        return self._dir / "pty.sock"

    def accept(self) -> socket.socket:
        self._listener.settimeout(2.0)
        self._peer = self._listener.accept()[0]
        return self._peer

    def close(self) -> None:
        if self._peer is not None:
            self._peer.close()
        self._listener.close()
        shutil.rmtree(self._dir, ignore_errors=True)


@pytest.fixture
def daemon() -> Iterator[_Daemon]:
    daemon = _Daemon()
    try:
        yield daemon
    finally:
        daemon.close()


def _link(path: Path) -> tuple[TerminalLink, Inbox]:
    inbox = Inbox(WakeGate())
    return terminal_link_at(inbox, path), inbox


def _serve_until(link: TerminalLink, inbox: Inbox, count: int) -> list[Arrival]:
    seen: list[Arrival] = []
    deadline = time.monotonic() + 3.0
    while len(seen) < count and time.monotonic() < deadline:
        link.serve()
        seen.extend(inbox.drain())
        time.sleep(0.005)
    return seen


def test_nothing_is_dialled_until_a_terminal_is_wanted(daemon: _Daemon) -> None:
    link, inbox = _link(daemon.path)
    link.serve()
    assert (inbox.drain(), link.is_connected) == ((), False)


def test_a_wanted_daemon_is_dialled_and_reported_with_the_link_id(
    daemon: _Daemon,
) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(7)
    assert _serve_until(link, inbox, 1) == [TerminalUp(7)]
    link.close()


def test_a_posted_request_is_carried_out_by_apply(daemon: _Daemon) -> None:
    link, inbox = _link(daemon.path)
    link.apply(TerminalWanted(9))
    assert _serve_until(link, inbox, 1) == [TerminalUp(9)]
    link.apply(TerminalReleased())
    assert not link.is_connected


def test_daemon_frames_arrive_in_one_batch_tagged_with_the_link_id(
    daemon: _Daemon,
) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(7)
    _serve_until(link, inbox, 1)
    daemon.accept().sendall(_FRAME.encode())
    assert _serve_until(link, inbox, 1) == [TerminalFrames(7, (_FRAME,))]
    link.close()


def test_a_frame_the_render_thread_sends_reaches_the_daemon(daemon: _Daemon) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, inbox, 1)
    peer = daemon.accept()
    link.send(_FRAME)
    link.serve()
    peer.settimeout(2.0)
    assert FrameDecoder().feed(peer.recv(4096)) == [_FRAME]
    link.close()


def test_a_hung_up_daemon_is_reported_down_with_its_path(daemon: _Daemon) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(3)
    _serve_until(link, inbox, 1)
    daemon.accept().close()
    arrivals = _serve_until(link, inbox, 1)
    assert arrivals == [TerminalDown(3, f"{daemon.path}: terminal stream disconnected")]
    assert not link.is_connected


def test_an_unreachable_daemon_is_reported_down_not_raised() -> None:
    link, inbox = _link(Path("/nonexistent/pty.sock"))
    link.wanted(2)
    (down,) = _serve_until(link, inbox, 1)
    assert isinstance(down, TerminalDown)
    assert down.link_id == 2
    assert down.message.startswith("/nonexistent/pty.sock: ")
    assert "terminal socket unavailable" in down.message


def test_missing_default_relay_does_not_fall_back_to_the_daemon(
    daemon: _Daemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("LUX_PTY_SOCKET", str(daemon.path))
    inbox = Inbox(WakeGate())
    link = TerminalLink(inbox)
    try:
        link.wanted(2)
        (down,) = _serve_until(link, inbox, 1)
        assert isinstance(down, TerminalDown)
        assert down.link_id == 2
        assert down.message.startswith(
            f"{tmp_path / '.punt-labs/lux/terminal-relay.sock'}: "
        )
        assert not link.is_connected
    finally:
        link.close()


def test_a_dropped_stream_closes_the_socket_and_names_the_next_link(
    daemon: _Daemon,
) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, inbox, 1)
    link.dropped(2, "unexpected terminal channel", is_refusal=False)
    assert inbox.drain() == (
        TerminalDown(2, f"{daemon.path}: unexpected terminal channel"),
    )
    assert not link.is_connected


def test_a_refusal_is_reported_with_the_daemons_words(daemon: _Daemon) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, inbox, 1)
    link.dropped(2, _REASON, is_refusal=True)
    assert inbox.drain() == (TerminalDown(2, _REASON),)


def test_a_refusal_is_not_redialled_every_second(daemon: _Daemon) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, inbox, 1)
    link.dropped(2, _REASON, is_refusal=True)
    inbox.drain()
    link.serve()
    assert (inbox.drain(), link.is_connected) == ((), False)


def test_a_refusal_is_logged_as_a_warning_once(
    daemon: _Daemon, caplog: pytest.LogCaptureFixture
) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    with caplog.at_level(logging.DEBUG):
        for link_id in (2, 3, 4):
            _serve_until(link, inbox, 1)
            link.dropped(link_id, _REASON, is_refusal=True)
            link._redial._retry_at = 0.0  # the long backoff has passed
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert _REASON in warnings[0].getMessage()


def test_a_hostile_refusal_reason_cannot_forge_a_log_line(
    daemon: _Daemon, caplog: pytest.LogCaptureFixture
) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, inbox, 1)
    with caplog.at_level(logging.DEBUG):
        link.dropped(2, "a\nWARNING forged" + "z" * 5000, is_refusal=True)
    assert all("\n" not in r.getMessage() for r in caplog.records)


def test_a_replaced_socket_node_is_dialled_at_once_after_a_refusal(
    daemon: _Daemon,
) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, inbox, 1)
    link.dropped(2, _REASON, is_refusal=True)
    inbox.drain()
    replacement = _Daemon()
    try:
        replacement.path.replace(daemon.path)
        assert _serve_until(link, inbox, 1) == [TerminalUp(2)]
    finally:
        link.close()
        replacement._listener.close()
        shutil.rmtree(replacement._dir, ignore_errors=True)


def test_a_repeated_disconnect_reason_is_a_warning_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    link, inbox = _link(Path("/nonexistent/pty.sock"))
    link.wanted(1)
    with caplog.at_level(logging.DEBUG):
        for _ in range(4):
            link._redial._retry_at = 0.0
            link.serve()
    inbox.drain()
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1


def test_releasing_sends_queued_input_then_closes(daemon: _Daemon) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, inbox, 1)
    peer = daemon.accept()
    link.send(_FRAME)
    link.released()
    peer.settimeout(2.0)
    assert FrameDecoder().feed(peer.recv(4096)) == [_FRAME]
    assert not link.is_connected


def test_a_released_link_is_not_redialled(daemon: _Daemon) -> None:
    link, inbox = _link(daemon.path)
    link.wanted(1)
    _serve_until(link, inbox, 1)
    link.released()
    link.serve()
    assert (inbox.drain(), link.is_connected) == ((), False)


def test_the_connection_thread_dials_reads_and_writes_the_relay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The render side only posts and drains: the thread owns the relay socket."""
    handler = RecordingHandler()
    with (
        tempfile.TemporaryDirectory(prefix="lxhome-", dir="/tmp") as home,
        ServedDisplay(handler) as server,
    ):
        monkeypatch.setenv("HOME", home)
        path = Path(home) / ".punt-labs/lux/terminal-relay.sock"
        path.parent.mkdir(parents=True)
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(path))
        listener.listen(1)
        listener.settimeout(3.0)
        try:
            server.thread.outbox.post(TerminalWanted(5))
            peer, _ = listener.accept()
            assert wait_for(server, 1) == [TerminalUp(5)]
            server.thread.outbox.post(TerminalSend(_FRAME))
            peer.settimeout(3.0)
            assert FrameDecoder().feed(peer.recv(4096)) == [_FRAME]
            peer.sendall(_FRAME.encode())
            assert wait_for(server, 1) == [TerminalFrames(5, (_FRAME,))]
            peer.close()
        finally:
            listener.close()
