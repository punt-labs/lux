"""Exercise the terminal tunnel with local Unix streams."""

from __future__ import annotations

import asyncio
import gc
import json
import logging
import socket
import ssl
import struct
import tempfile
import threading
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path

import pytest

from punt_lux.hub import terminal_tunnel
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.handshake_outcome import HandshakeResult
from punt_lux.hub.terminal_stream import UnixTerminalStream
from punt_lux.hub.terminal_tunnel import TerminalTunnel
from punt_lux.hub.tls_terminal_stream import TlsTerminalStream
from punt_lux.kernel import first_report
from punt_lux.kernel.credentials import PeerCredentials
from punt_lux.terminal.connection import TerminalConnection
from punt_lux.wire.model import ReadyMessage
from punt_lux.wire.model.frame_header import HEADER_FORMAT, HEADER_SIZE
from punt_lux.wire.model.framing import encode_message
from punt_lux.wire.stream.frames import Frame, FrameKind
from tests.kernel.test_tls_residue import TlsLinks

type _Stream = tuple[asyncio.StreamReader, asyncio.StreamWriter]
type _Exercise = Callable[
    [asyncio.Queue[_Stream], asyncio.Queue[_Stream], list[dict[str, object]]],
    Awaitable[None],
]


class _Dialer:
    """Hand out one socket, once released; later dials find no Display."""

    def __init__(
        self, sock: socket.socket, release: threading.Event | None = None
    ) -> None:
        self.dialling = threading.Event()
        self._sockets = [sock]
        self._release = release

    def dial(self, connect_timeout: float) -> HandshakeResult:
        self.dialling.set()
        if self._release is not None:
            assert self._release.wait(connect_timeout)
        if not self._sockets:
            raise OSError("no Display")
        return HandshakeResult(self._sockets.pop(), "test", ReadyMessage())


def _run(
    exercise: _Exercise,
    *,
    answer: str = "accepted",
    daemon: bool = True,
    unanswered: int = 0,
) -> None:
    """Run ``exercise`` against a tunnel between a fake Display and daemon."""

    async def main() -> None:
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        displays: asyncio.Queue[_Stream] = asyncio.Queue()
        daemons: asyncio.Queue[_Stream] = asyncio.Queue()
        connects: list[dict[str, object]] = []
        writers: list[asyncio.StreamWriter] = []

        async def greet(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            writers.append(writer)
            writer.write(encode_message(ReadyMessage()))
            with suppress(asyncio.IncompleteReadError):
                header = await reader.readexactly(HEADER_SIZE)
                (length,) = struct.unpack(HEADER_FORMAT, header)
                connects.append(json.loads(await reader.readexactly(length)))
                if len(connects) <= unanswered:
                    return
                reply = json.dumps({"type": answer, "seq": 1}).encode()
                writer.write(struct.pack(HEADER_FORMAT, len(reply)) + reply)
                displays.put_nowait((reader, writer))

        def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            writers.append(writer)
            daemons.put_nowait((reader, writer))

        dialer = HandshakeConnector(
            name="t", kind="terminal", socket_path=root / "display", auto_spawn=False
        )
        servers = [await asyncio.start_unix_server(greet, root / "display")]
        if daemon:
            servers.append(await asyncio.start_unix_server(accept, root / "pty"))
        try:
            async with TerminalTunnel(dialer, root / "pty").running():
                await exercise(displays, daemons, connects)
        finally:
            for writer in writers:
                writer.close()
            for server in servers:
                server.close()

    asyncio.run(asyncio.wait_for(main(), 15))


@pytest.mark.parametrize("first_close", ["display", "daemon"])
def test_bytes_cross_both_ways_and_the_tunnel_redials(
    first_close: str, caplog: pytest.LogCaptureFixture
) -> None:
    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        connects: list[dict[str, object]],
    ) -> None:
        reader, writer = await displays.get()
        assert connects[0]["kind"] == "terminal"
        await asyncio.sleep(0.05)
        assert daemons.empty()  # no daemon connection until the Display speaks
        request = bytes(range(256)) * 2048
        writer.write(request)
        far_reader, far_writer = await daemons.get()
        assert await far_reader.readexactly(len(request)) == request
        far_writer.write(request[::-1])
        assert await reader.readexactly(len(request)) == request[::-1]
        if first_close == "display":
            writer.close()
            assert await far_reader.read() == b""
        else:
            far_writer.close()
            assert await reader.read() == b""
        await displays.get()

    _run(exercise)
    assert _warnings(caplog) == []  # a terminal that ends normally is not news


def test_an_unreachable_daemon_closes_the_display_stream(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def exercise(
        displays: asyncio.Queue[_Stream],
        _daemons: asyncio.Queue[_Stream],
        _connects: list[dict[str, object]],
    ) -> None:
        reader, writer = await displays.get()
        writer.write(b"hello")
        assert await reader.read() == b""

    _run(exercise, daemon=False)

    (warning,) = _warnings(caplog)
    assert warning.startswith(
        "terminal tunnel: cannot reach this machine's terminal daemon (luxd-pty) at /"
    )
    assert "/pty: [Errno 2] " in warning


def test_a_refused_stream_never_reaches_the_daemon() -> None:
    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        _connects: list[dict[str, object]],
    ) -> None:
        reader, writer = await displays.get()
        writer.write(b"hello")
        assert await reader.read() == b""
        assert daemons.empty()

    _run(exercise, answer="rejected")


def test_a_peer_of_another_user_gets_no_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    inspected: list[bool] = []

    def deny(_cls: object, _peer: object) -> None:
        inspected.append(True)
        raise PermissionError("not the same user")

    monkeypatch.setattr(PeerCredentials, "require_same_user", classmethod(deny))

    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        _connects: list[dict[str, object]],
    ) -> None:
        reader, _ = await displays.get()
        with suppress(ConnectionResetError):  # closed with the acceptance unread
            assert await reader.read() == b""
        assert daemons.empty()

    _run(exercise)
    assert inspected


def test_an_unaccepted_stream_is_given_up_and_redialled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(terminal_tunnel, "_DIAL_TIMEOUT", 0.3)

    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        connects: list[dict[str, object]],
    ) -> None:
        await displays.get()
        assert len(connects) == 2
        assert daemons.empty()

    _run(exercise, unanswered=1)


def test_a_stream_closed_before_the_display_speaks_is_redialled() -> None:
    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        _connects: list[dict[str, object]],
    ) -> None:
        _, writer = await displays.get()
        writer.close()
        await displays.get()
        assert daemons.empty()

    _run(exercise)


def test_stopping_the_tunnel_closes_both_legs() -> None:
    async def main() -> None:
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        near, display = socket.socketpair()
        daemons: asyncio.Queue[_Stream] = asyncio.Queue()

        def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            daemons.put_nowait((reader, writer))

        server = await asyncio.start_unix_server(accept, root / "pty")
        reply = json.dumps({"type": "accepted"}).encode()
        display.sendall(struct.pack(HEADER_FORMAT, len(reply)) + reply + b"hello")
        reader, writer = await asyncio.open_unix_connection(sock=display)
        async with TerminalTunnel(_Dialer(near), root / "pty").running():
            far_reader, far_writer = await daemons.get()
            assert await far_reader.readexactly(5) == b"hello"
        assert await far_reader.read() == b""
        assert await reader.read() == b""
        for stream in (writer, far_writer):
            stream.close()
        server.close()

    asyncio.run(asyncio.wait_for(main(), 15))


def test_a_dial_that_finishes_after_the_stop_is_closed() -> None:
    near, far = socket.socketpair()
    release = threading.Event()
    dialer = _Dialer(near, release)

    async def main() -> None:
        async with TerminalTunnel(dialer, Path("unused")).running():
            while not dialer.dialling.is_set():
                await asyncio.sleep(0.01)
        release.set()
        while near.fileno() != -1:
            await asyncio.sleep(0.01)

    with far:
        asyncio.run(asyncio.wait_for(main(), 15))
        far.settimeout(3.0)
        assert far.recv(1) == b""


def test_a_daemon_of_another_user_is_given_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inspected: list[object] = []

    def deny_the_daemon(_cls: object, peer: object) -> None:
        inspected.append(peer)
        if len(inspected) == 2:
            raise PermissionError("not the same user")

    monkeypatch.setattr(
        PeerCredentials, "require_same_user", classmethod(deny_the_daemon)
    )

    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        _connects: list[dict[str, object]],
    ) -> None:
        reader, writer = await displays.get()
        writer.write(b"hello")
        far_reader, _ = await daemons.get()
        assert await far_reader.read() == b""
        assert await reader.read() == b""

    _run(exercise)


def test_stopping_an_unused_tunnel_closes_its_display_stream() -> None:
    near, display = socket.socketpair()

    async def main() -> None:
        reply = json.dumps({"type": "accepted"}).encode()
        display.sendall(struct.pack(HEADER_FORMAT, len(reply)) + reply)
        reader, writer = await asyncio.open_unix_connection(sock=display)
        async with TerminalTunnel(_Dialer(near), Path("unused")).running():
            await asyncio.sleep(0.05)
        # A tunnel stopped before it read the reply closes with a reset, not an EOF.
        with suppress(ConnectionResetError):
            assert await reader.read() == b""
        writer.close()

    asyncio.run(asyncio.wait_for(main(), 15))


class _Outages:
    """Fail, accept one connection and drop it, then fail the same way again."""

    def __init__(self) -> None:
        self.dials = 0
        self.kept: list[socket.socket] = []

    def dial(self, connect_timeout: float) -> HandshakeResult:
        self.dials += 1
        if self.dials != 2:
            raise OSError("no Display")
        near, far = socket.socketpair()
        reply = json.dumps({"type": "accepted"}).encode()
        far.sendall(struct.pack(HEADER_FORMAT, len(reply)) + reply)
        far.shutdown(socket.SHUT_WR)
        self.kept.append(far)
        return HandshakeResult(near, "test", ReadyMessage())


def _endings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.INFO and r.name == terminal_tunnel.__name__
    ]


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


@pytest.mark.parametrize(("lasting", "reports"), [(60.0, 1), (0.0, 2)])
def test_an_outage_is_reported_again_only_after_a_link_that_lasted(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    lasting: float,
    reports: int,
) -> None:
    monkeypatch.setattr(first_report, "LASTED_S", lasting, raising=False)
    monkeypatch.setattr(terminal_tunnel, "_FIRST_RETRY_S", 0.01)
    monkeypatch.setattr(terminal_tunnel, "_RETRY_LIMIT_S", 0.02)
    dialer = _Outages()

    async def main() -> None:
        async with TerminalTunnel(dialer, Path("unused")).running():
            while dialer.dials < 6:
                await asyncio.sleep(0.01)

    try:
        asyncio.run(asyncio.wait_for(main(), 15))
    finally:
        for far in dialer.kept:
            far.close()
    assert _warnings(caplog).count("terminal tunnel: no Display") == reports


def test_a_silent_display_is_reported_as_not_answering(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(terminal_tunnel, "_DIAL_TIMEOUT", 0.2)
    near, far = socket.socketpair()

    async def main() -> None:
        async with TerminalTunnel(_Dialer(near), Path("unused")).running():
            await asyncio.sleep(0.5)

    with far:
        asyncio.run(asyncio.wait_for(main(), 15))
    assert "terminal tunnel: the Display at test did not answer" in _warnings(caplog)


class _Scripted:
    """A fake Display that accepts each connection and closes it, as scripted.

    A step is ``None`` for a Display that is down, or the seconds it holds the
    accepted connection before closing it without a byte. The last step repeats.
    """

    def __init__(self, *steps: float | None) -> None:
        self.dialled: list[float] = []
        self._answered = 0
        self._steps = list(steps)
        self._timers: list[threading.Timer] = []

    def dial(self, connect_timeout: float) -> HandshakeResult:
        self.dialled.append(time.monotonic())
        try:
            return self._answer()
        finally:
            self._answered += 1

    def _answer(self) -> HandshakeResult:
        held = self._steps.pop(0) if len(self._steps) > 1 else self._steps[0]
        if held is None:
            raise OSError("no Display")
        near, far = socket.socketpair()
        reply = json.dumps({"type": "accepted"}).encode()
        far.sendall(struct.pack(HEADER_FORMAT, len(reply)) + reply)
        timer = threading.Timer(held, far.close)
        self._timers.append(timer)
        timer.start()
        return HandshakeResult(near, "test", ReadyMessage())

    def gaps_over(self, dials: int) -> list[float]:
        """Run a tunnel against this Display and return the waits between dials."""

        async def main() -> None:
            async with TerminalTunnel(self, Path("unused")).running():
                while self._answered < dials:  # a dial begun is not yet a timer to join
                    await asyncio.sleep(0.005)

        try:
            asyncio.run(asyncio.wait_for(main(), 15))
        finally:
            for timer in self._timers:
                timer.join()
        return [
            later - early
            for early, later in zip(self.dialled, self.dialled[1:], strict=False)
        ]


@pytest.fixture
def quick_redials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shrink every redial delay; quiet closes may wait far longer than failures."""
    monkeypatch.setattr(terminal_tunnel, "_FIRST_RETRY_S", 0.01)
    monkeypatch.setattr(terminal_tunnel, "_RETRY_LIMIT_S", 0.02)
    monkeypatch.setattr(terminal_tunnel, "_BRIEF_RETRY_LIMIT_S", 0.64, raising=False)
    monkeypatch.setattr(terminal_tunnel, "_BRIEF_LINK_S", 0.2, raising=False)


@pytest.mark.usefixtures("quick_redials")
@pytest.mark.parametrize("duration", [None, 0.4], ids=["display-down", "lasting-link"])
def test_retry_schedule_resets_after_failure_or_lasting_link(
    duration: float | None,
) -> None:
    pace = terminal_tunnel._RedialPace()
    delays = [pace.after(pace.unused(0.0)) for _ in range(7)]
    assert delays == [0.02, 0.04, 0.08, 0.16, 0.32, 0.64, 0.64]
    if duration is None:
        assert pace.after("failed") == 0.02
    else:
        assert pace.after(pace.unused(duration)) == 0.01
    assert pace.after(pace.unused(0.0)) == 0.02


@pytest.mark.usefixtures("quick_redials")
@pytest.mark.parametrize("ending", [None, 0.4], ids=["display-down", "lasting-link"])
def test_redial_loop_requests_the_reset_delay(
    monkeypatch: pytest.MonkeyPatch, ending: float | None
) -> None:
    # Keep real socket handshakes and EOF. Supply elapsed times independently
    # of the host scheduler and record the waits the serving loop requests.
    waits: list[float] = []
    unused = terminal_tunnel._RedialPace.unused
    durations = iter([0.0] * 6 + ([] if ending is None else [ending]) + [0.0])

    def classify(_elapsed: float) -> terminal_tunnel._Ending:
        return unused(next(durations))

    async def record(delay: float) -> None:
        waits.append(delay)
        if len(waits) == 8:
            raise asyncio.CancelledError

    monkeypatch.setattr(terminal_tunnel._RedialPace, "unused", staticmethod(classify))
    monkeypatch.setattr(asyncio, "sleep", record)
    display = _Scripted(*([0.0] * 6), None if ending is None else 0.0, 0.0)
    tunnel = TerminalTunnel(display, Path("unused"))

    async def run() -> None:
        await asyncio.wait_for(tunnel._serve(), timeout=15)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run())
    assert waits == [
        0.02,
        0.04,
        0.08,
        0.16,
        0.32,
        0.64,
        0.02 if ending is None else 0.01,
        0.02,
    ]


@pytest.mark.slow
@pytest.mark.usefixtures("quick_redials")
def test_a_run_of_quiet_closes_is_redialled_ever_more_slowly() -> None:
    gaps = _Scripted(0.0).gaps_over(7)

    assert gaps[-1] >= 0.6


@pytest.mark.slow
@pytest.mark.usefixtures("quick_redials")
@pytest.mark.parametrize("ending", [None, 0.4], ids=["display-down", "lasting-link"])
def test_a_failure_or_a_lasting_link_ends_the_slow_redials(
    ending: float | None,
) -> None:
    gaps = _Scripted(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, ending, 0.0).gaps_over(9)

    assert gaps[5] >= 0.6  # the run had slowed down
    assert gaps[7] < 0.3


def test_a_dead_display_does_not_break_the_next_terminal_link(tmp_path: Path) -> None:
    links = TlsLinks(tmp_path)

    async def main() -> None:
        dead_sock, dead_peer = links.pair()
        healthy_sock, healthy_peer = links.pair()
        dead = TlsTerminalStream(dead_sock)
        healthy = TlsTerminalStream(healthy_sock)
        dead_peer.close()
        with pytest.raises(OSError, match=r"Broken pipe|reset"):
            for _ in range(100):
                await dead.send(b"y" * 100)
                await asyncio.sleep(0.01)
        reading = asyncio.create_task(healthy.read(1))
        await asyncio.sleep(0.05)
        assert not reading.done(), f"the idle link ended: {reading.exception()!r}"
        healthy_peer.sendall(b"z")
        assert await reading == b"z"

    try:
        asyncio.run(asyncio.wait_for(main(), 15))
    finally:
        links.close()


class _TlsDialer:
    """Hand out TLS connections that already carry the Display's acceptance."""

    def __init__(self, links: TlsLinks) -> None:
        self.peers: list[ssl.SSLSocket] = []
        self._links = links

    def dial(self, connect_timeout: float) -> HandshakeResult:
        sock, peer = self._links.pair()
        reply = json.dumps({"type": "accepted"}).encode()
        peer.sendall(struct.pack(HEADER_FORMAT, len(reply)) + reply)
        self.peers.append(peer)
        return HandshakeResult(sock, "test", ReadyMessage())


def test_a_broken_tls_link_is_closed_and_redialled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(terminal_tunnel, "_FIRST_RETRY_S", 0.01)
    links = TlsLinks(tmp_path)
    dialer = _TlsDialer(links)

    async def main() -> None:
        async with TerminalTunnel(dialer, Path("unused")).running():
            while not dialer.peers:
                await asyncio.sleep(0.01)
            dialer.peers[0].close()
            while len(dialer.peers) < 2:
                await asyncio.sleep(0.01)

    try:
        asyncio.run(asyncio.wait_for(main(), 15))
    finally:
        links.close()


def test_the_display_side_of_a_terminal_survives_a_dead_link(tmp_path: Path) -> None:
    links = TlsLinks(tmp_path)
    try:
        dead_sock, dead_peer = links.pair()
        healthy_sock, _ = links.pair()
        dead = TerminalConnection.adopt(dead_sock)
        healthy = TerminalConnection.adopt(healthy_sock)
        dead_peer.close()

        for _ in range(20):  # the write fails once the peer's reset arrives
            dead.queue(Frame(1, FrameKind.DATA, b"y" * 100))
            dead.drain(0.1)
            time.sleep(0.01)

        assert healthy.pump() == []
    finally:
        links.close()


@pytest.mark.usefixtures("quick_redials")
def test_repeated_unused_closes_are_reported_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    _Scripted(0.0).gaps_over(4)

    (warning,) = _warnings(caplog)
    assert warning.startswith(
        "terminal tunnel: the Display at test closed a terminal connection unused"
    )


def test_a_link_in_use_that_fails_says_which_side_and_why(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    links = TlsLinks(tmp_path)
    dialer = _TlsDialer(links)

    async def main() -> None:
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        daemons: asyncio.Queue[_Stream] = asyncio.Queue()

        def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            daemons.put_nowait((reader, writer))

        server = await asyncio.start_unix_server(accept, root / "pty")
        async with TerminalTunnel(dialer, root / "pty").running():
            while not dialer.peers:
                await asyncio.sleep(0.01)
            dialer.peers[0].sendall(b"hello")
            reader, writer = await daemons.get()
            assert await reader.readexactly(5) == b"hello"
            linger = struct.pack("ii", 1, 0)
            dialer.peers[0].setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
            dialer.peers[0].close()
            assert await reader.read() == b""
        writer.close()
        server.close()

    try:
        asyncio.run(asyncio.wait_for(main(), 15))
    finally:
        links.close()
    (ending,) = _endings(caplog)
    assert ending.startswith("terminal link to the Display at test ended: ")
    assert "reset" in ending
    assert _warnings(caplog) == []


def test_a_failed_terminal_read_leaves_the_other_links_waiting(tmp_path: Path) -> None:
    links = TlsLinks(tmp_path)
    try:
        dead_sock, peer = links.pair()
        healthy, _ = links.pair()
        dead = TerminalConnection.adopt(dead_sock)
        links.reset_peer(dead_sock, peer)

        with pytest.raises((BrokenPipeError, ConnectionResetError)):
            dead.pump()

        with pytest.raises(ssl.SSLWantReadError):
            healthy.recv(1)
    finally:
        links.close()


class _FloodedDisplay:
    """One Display that never reads what it is sent; the next dial fails."""

    def __init__(self, links: TlsLinks | None = None) -> None:
        self.far: list[socket.socket] = []
        self.release = threading.Event()
        self.failure = ""
        self._links = links  # None: a Display on this machine, over a Unix socket

    def dial(self, connect_timeout: float) -> HandshakeResult:
        if self.far:
            assert self.release.wait(connect_timeout)
            failure, self.failure = self.failure, "no Display"
            raise OSError(failure)
        near, far = self._links.pair() if self._links else socket.socketpair()
        reply = json.dumps({"type": "accepted"}).encode()
        far.sendall(struct.pack(HEADER_FORMAT, len(reply)) + reply + b"go")
        self.far.append(far)
        return HandshakeResult(near, "test", ReadyMessage())


async def _flood(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Print without end once the terminal is used, as a busy program does."""
    await reader.readexactly(2)
    with suppress(OSError):
        while True:
            writer.write(b"y" * 65536)
            await writer.drain()


@pytest.mark.parametrize("over_tls", [False, True])
def test_closing_a_printing_terminal_is_one_plain_line_and_no_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, over_tls: bool
) -> None:
    caplog.set_level(logging.INFO)
    links = TlsLinks(tmp_path)
    display = _FloodedDisplay(links if over_tls else None)
    prefix = "terminal link to the Display at test ended: "

    async def main() -> None:
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        server = await asyncio.start_unix_server(_flood, root / "pty")
        async with TerminalTunnel(display, root / "pty").running():
            while not display.far:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.3)  # the Display's buffer fills
            display.far[0].close()  # with output unread, as a closed window does
            while not _endings(caplog):
                await asyncio.sleep(0.01)
            assert _warnings(caplog) == []
            display.failure = _endings(caplog)[0].removeprefix(prefix)
            cause = display.failure
            display.release.set()
            while f"terminal tunnel: {cause}" not in _warnings(caplog):
                await asyncio.sleep(0.01)
        server.close()

    try:
        asyncio.run(asyncio.wait_for(main(), 15))
    finally:
        links.close()
    (ending,) = _endings(caplog)
    assert ending.startswith(prefix)


def test_stopping_the_tunnel_under_a_flood_says_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    display = _FloodedDisplay()

    async def main() -> None:
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        server = await asyncio.start_unix_server(_flood, root / "pty")
        async with TerminalTunnel(display, root / "pty").running():
            while not display.far:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.3)
        server.close()

    asyncio.run(asyncio.wait_for(main(), 15))
    gc.collect()  # a pump whose error nobody took is reported when it is collected
    display.far[0].close()
    assert _endings(caplog) == []
    assert [r.getMessage() for r in caplog.records if r.levelno > logging.INFO] == []


def test_an_error_that_is_no_link_failure_is_a_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    display = _FloodedDisplay()
    send = UnixTerminalStream.send

    async def main() -> None:
        async def broken(stream: UnixTerminalStream, data: bytes) -> None:
            if data != b"go":
                raise TypeError("a mistake in the Hub")
            await send(stream, data)

        monkeypatch.setattr(UnixTerminalStream, "send", broken)
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        server = await asyncio.start_unix_server(_flood, root / "pty")
        async with TerminalTunnel(display, root / "pty").running():
            while not _warnings(caplog):
                await asyncio.sleep(0.01)
        server.close()

    asyncio.run(asyncio.wait_for(main(), 15))
    display.far[0].close()
    assert _warnings(caplog) == ["terminal tunnel: a mistake in the Hub"]
    assert _endings(caplog) == []
    display.release.set()  # let the waiting dial go
