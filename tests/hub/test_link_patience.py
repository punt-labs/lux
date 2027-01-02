"""What a direct link is given, and what it is not: callers and the opening write."""

from __future__ import annotations

import logging
import math
import socket
import threading
import time
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from punt_lux.hub.accept_ledger import MAX_UNACCEPTED, AcceptLedger, Unaccepted
from punt_lux.hub.dial_generation import DialEnds, DialGeneration
from punt_lux.hub.dial_writer import DialWriter
from punt_lux.hub.display_busy import DisplayBusyError
from punt_lux.hub.display_requests import DisplayRequests
from punt_lux.hub.handshake_outcome import HandshakeResult
from punt_lux.hub.socket_line import SocketLine
from punt_lux.kernel.bounded_send import BoundedSend, TornStreamError
from punt_lux.kernel.connection_timing import LinkPatience
from punt_lux.trust import CertificateAuthority
from punt_lux.wire.model import PingMessage, QueryRequest, ReadyMessage
from tests.wire.model.test_cross_host_connector import _display_context, _hub_context

if TYPE_CHECKING:
    import ssl
    from collections.abc import Iterator
    from pathlib import Path

    from punt_lux.hub.socket_line import WriteWaiter
    from punt_lux.kernel.write_progress import ProgressSource

_DIRECT = 31.0


@pytest.fixture
def full_pair() -> Iterator[socket.socket]:
    """A socket whose send buffer is full: its peer never reads."""
    ours, theirs = socket.socketpair()
    ours.setblocking(False)
    with pytest.raises(BlockingIOError):
        while True:
            ours.send(b"x" * 65536)
    yield ours
    ours.close()
    theirs.close()


@pytest.fixture(autouse=True)
def short_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("punt_lux.hub.socket_line.SCENE_WRITE_DEADLINE_SECONDS", 0.2)


def _later(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    now = time.monotonic() + seconds
    monkeypatch.setattr("time.monotonic", lambda: now)


@pytest.mark.parametrize(
    ("floor", "silent_after", "is_silent"),
    [(0.0, 1.0, True), (_DIRECT, 30.0, False), (_DIRECT, 32.0, True)],
)
def test_silence_is_judged_by_the_links_patience(
    monkeypatch: pytest.MonkeyPatch,
    floor: float,
    silent_after: float,
    is_silent: bool,
) -> None:
    line = SocketLine(LinkPatience(floor))

    _later(monkeypatch, silent_after)

    assert line.silent_for() is is_silent


@pytest.mark.parametrize(("now", "is_silent"), [(90.0, False), (92.0, True)])
def test_silence_starts_when_the_oldest_unanswered_frame_was_written(
    monkeypatch: pytest.MonkeyPatch, now: float, is_silent: bool
) -> None:
    written = time.monotonic() + 60.0  # a write that took a minute
    line = SocketLine(LinkPatience(_DIRECT), owed_since=lambda: written)

    _later(monkeypatch, now)

    assert line.silent_for() is is_silent


def test_the_ledger_dates_silence_by_its_oldest_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger = AcceptLedger()
    start = time.monotonic()
    ledger.enter(Unaccepted.connect())
    _later(monkeypatch, 60.0)
    ledger.enter(Unaccepted(seq=2, kind="ping", scene_id=None))

    assert ledger.owed_since < start + 1.0


@pytest.mark.parametrize("floor", [_DIRECT])
def test_a_write_in_progress_is_never_silent_on_a_direct_link(
    monkeypatch: pytest.MonkeyPatch, floor: float
) -> None:
    line = SocketLine(LinkPatience(floor))

    with line.writing() as free:
        assert free
        _later(monkeypatch, 40.0)

        assert not line.silent_for()


def test_a_waiter_refused_the_line_leaves_the_writer_its_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line = SocketLine(LinkPatience(_DIRECT))
    refused: list[bool] = []

    def wait_behind() -> None:
        with line.writing("request") as free:
            refused.append(free)

    with line.writing() as free:
        assert free
        waiter = threading.Thread(target=wait_behind)
        waiter.start()
        waiter.join(3.0)
        _later(monkeypatch, 40.0)

        assert (refused, line.silent_for()) == ([False], False)


def test_a_quiet_direct_link_is_logged_once_and_once_when_heard_again(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="punt_lux.hub")
    start = time.monotonic()
    line = SocketLine(LinkPatience(_DIRECT), owed_since=lambda: start)

    for after in (5.0, 7.0, 9.0):
        _later(monkeypatch, after)
        line.watch_for_quiet("display-host")
    line.moved()
    line.moved()

    said = [r.getMessage() for r in caplog.records]
    assert [m.rsplit(" ", 3)[0] for m in said] == [
        "nothing has come back over the direct link to display-host",
        "something came back over the direct link to display-host",
    ]


@pytest.mark.parametrize(
    ("floor", "owed_for"),
    [(_DIRECT, None), (_DIRECT, 0.1), (0.0, 5.0)],
    ids=["idle", "just-written", "local"],
)
def test_a_link_with_nothing_overdue_or_on_one_machine_is_not_called_quiet(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    floor: float,
    owed_for: float | None,  # None: nothing is unanswered
) -> None:
    caplog.set_level(logging.INFO, logger="punt_lux.hub")
    now = time.monotonic() + 5.0
    owed_since = -math.inf if owed_for is None else now - owed_for
    line = SocketLine(LinkPatience(floor), owed_since=lambda: owed_since)

    _later(monkeypatch, 5.0)
    line.watch_for_quiet("display-host")

    assert caplog.records == []


@pytest.fixture
def tls_pair(tmp_path: Path) -> Iterator[tuple[ssl.SSLSocket, ssl.SSLSocket]]:
    """A TLS client and server over one socket pair, with little room in flight."""
    authority = CertificateAuthority.create()
    near, far = socket.socketpair()
    near.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
    served: list[ssl.SSLSocket] = []
    server = _display_context(authority, tmp_path)
    accepting = threading.Thread(
        target=lambda: served.append(server.wrap_socket(far, server_side=True))
    )
    accepting.start()
    client = _hub_context(authority, tmp_path).wrap_socket(
        near, server_hostname="localhost"
    )
    accepting.join(3.0)
    client.setblocking(False)
    yield client, served[0]
    client.close()
    served[0].close()


def test_a_tls_write_that_keeps_moving_outlasts_the_deadline(
    tls_pair: tuple[ssl.SSLSocket, ssl.SSLSocket], monkeypatch: pytest.MonkeyPatch
) -> None:
    deadline = 1.5  # a steady reader can leave a macOS sender waiting over 0.2 s
    monkeypatch.setattr(
        "punt_lux.hub.socket_line.SCENE_WRITE_DEADLINE_SECONDS", deadline
    )
    client, server = tls_pair
    wire = b"x" * 3_000_000
    taken: list[int] = []

    def trickle() -> None:
        while sum(taken) < len(wire) and (chunk := server.recv(65536)):
            taken.append(len(chunk))
            time.sleep(0.02)  # the whole write takes well over the deadline

    reader = threading.Thread(target=trickle, daemon=True)
    reader.start()
    line = SocketLine()
    began = time.monotonic()

    with line.writing() as free:
        assert free
        line.send(client, wire)

    took = time.monotonic() - began
    reader.join(10.0)
    assert (sum(taken), took > deadline) == (len(wire), True)


def test_a_tls_write_that_stops_part_way_leaves_the_stream_torn(
    tls_pair: tuple[ssl.SSLSocket, ssl.SSLSocket],
) -> None:
    client, _ = tls_pair  # the peer never reads

    with pytest.raises(TornStreamError):
        SocketLine().send(client, b"x" * 3_000_000)


@pytest.fixture
def direct_dial(
    tls_pair: tuple[ssl.SSLSocket, ssl.SSLSocket], monkeypatch: pytest.MonkeyPatch
) -> tuple[DialGeneration, list[str]]:
    """A dial over TLS whose Display answers nothing, and who ended it."""
    monkeypatch.setattr(
        "punt_lux.kernel.connection_timing._DIRECT_PATIENCE_SECONDS", 3.0
    )
    client, _ = tls_pair
    client.settimeout(None)
    ended: list[str] = []

    def end(dial: DialGeneration, cause: str) -> bool:
        ended.append(cause)
        return True

    ends = DialEnds(retire=end, by_writer=end)
    dial = DialGeneration(HandshakeResult(client, "display", ReadyMessage()), ends)
    return dial, ended


def test_a_query_behind_a_full_ledger_is_refused_soon_and_the_dial_kept(
    direct_dial: tuple[DialGeneration, list[str]],
) -> None:
    dial, ended = direct_dial
    for _ in range(MAX_UNACCEPTED):
        dial.send(PingMessage(ts=1.0))

    with pytest.raises(DisplayBusyError):
        dial.send_query(QueryRequest(id=1, method="get_display_info", params={}))

    assert ended == []


def test_an_unanswered_ping_within_the_patience_counts_as_alive(
    direct_dial: tuple[DialGeneration, list[str]],
) -> None:
    dial, _ = direct_dial
    exchange = MagicMock()
    exchange.exclusive.return_value.__enter__.return_value = 1.0
    exchange.answer.return_value = None  # the ping times out
    time.sleep(0.3)  # past the short deadline: nothing is moving

    assert DisplayRequests(dial, exchange).probe_alive(0.1)


def _writer(
    line: SocketLine, sock: socket.socket, failed: list[BaseException]
) -> DialWriter:
    return DialWriter(
        sock,
        line,
        require_open=lambda: None,
        room=lambda _: True,
        enter=lambda _: None,
        failed=failed.append,
        first_seq=1,
    )


def _ping(writer: DialWriter, waiter: WriteWaiter) -> None:
    writer.write(PingMessage(ts=1.0), lambda: None, lambda _: None, waiter=waiter)


def test_a_request_on_a_paused_direct_link_is_refused_and_the_dial_kept(
    full_pair: socket.socket, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed: list[BaseException] = []
    writer = _writer(SocketLine(LinkPatience(_DIRECT)), full_pair, failed)
    waited: list[float] = []

    def never_writable(
        _read: object, _write: object, _err: object, timeout: float
    ) -> tuple[list[int], list[int], list[int]]:
        waited.append(timeout)
        return [], [], []

    monkeypatch.setattr("select.select", never_writable)

    with pytest.raises(DisplayBusyError):
        _ping(writer, "request")

    assert (failed, waited) == ([], [0.2])  # the short deadline, not the patience


@pytest.mark.parametrize(
    ("floor", "waiter"),
    [(0.0, "request"), (0.0, "nobody"), (_DIRECT, "opening")],
)
def test_the_short_deadline_still_fails_the_dial(
    full_pair: socket.socket,
    floor: float,
    waiter: WriteWaiter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failed: list[BaseException] = []
    writer = _writer(SocketLine(LinkPatience(floor)), full_pair, failed)
    limits: list[float] = []
    plain = BoundedSend.send_while_progressing

    def noting(
        sender: BoundedSend,
        sock: socket.socket,
        data: bytes,
        clock: ProgressSource,
        window: float,
    ) -> None:
        limits.append(window)
        plain(sender, sock, data, clock, window)

    monkeypatch.setattr(BoundedSend, "send_while_progressing", noting)

    with pytest.raises(BlockingIOError):
        _ping(writer, waiter)

    assert (len(failed), limits) == (1, [0.2])
