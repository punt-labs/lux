"""CrossHostConnector / CrossHostEndpoint -- the Hub's TCP+mTLS client leg (W10).

Drives a real ``ssl`` handshake over TCP loopback against a stand-in Display
server that speaks the genuine ``ReadyMessage``/``ConnectMessage`` wire
sequence -- OpenSSL's mutual verification is what actually proves the Hub
presents a trusted leaf and the connect handshake completes, exactly as a real
remote Display would meet the Hub's dial. The Hub dials ``host="localhost"``
against a certificate whose SAN is ``localhost`` so ``check_hostname`` (now
mandatory) verifies over loopback.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import ssl
import struct
import sys
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.hub import cross_host_connector
from punt_lux.hub.cross_host_connector import CrossHostConnector
from punt_lux.hub.cross_host_link import CrossHostEndpoint
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.handshake_outcome import DisplayNotConnectedError
from punt_lux.hub.terminal_tunnel import TerminalTunnel
from punt_lux.trust import CertificateAuthority
from punt_lux.wire.model import ConnectMessage, ReadyMessage, recv_message, send_message
from punt_lux.wire.model.frame_header import HEADER_FORMAT
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from tests.display._mtls_harness import LoopbackListener
from tests.link_access import generation_of
from tests.wire.model.display_double import until

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.wire.model import Message


def _display_context(ca: CertificateAuthority, tmp_path: Path) -> ssl.SSLContext:
    """Server-side context: requires the Hub's client cert, presents its own.

    The leaf SAN is ``localhost`` so a Hub dialing ``host="localhost"`` with
    ``check_hostname=True`` matches it over the loopback interface.
    """
    ctx = ca.trust_anchor().build_ssl_context(purpose=ssl.Purpose.CLIENT_AUTH)
    key_pair, leaf = ca.issue_leaf("localhost")
    (tmp_path / "d.crt").write_bytes(leaf.to_pem())
    (tmp_path / "d.key").write_bytes(key_pair.to_pem())
    ctx.load_cert_chain(str(tmp_path / "d.crt"), str(tmp_path / "d.key"))
    return ctx


def _hub_context(ca: CertificateAuthority, tmp_path: Path) -> ssl.SSLContext:
    """Client-side context the Hub dials with: verifies the Display's leaf
    (``check_hostname`` + ``CERT_REQUIRED``, both mandatory) and presents its own."""
    ctx = ca.trust_anchor().build_ssl_context(purpose=ssl.Purpose.SERVER_AUTH)
    key_pair, leaf = ca.issue_leaf("hub1.example.com")
    (tmp_path / "h.crt").write_bytes(leaf.to_pem())
    (tmp_path / "h.key").write_bytes(key_pair.to_pem())
    ctx.load_cert_chain(str(tmp_path / "h.crt"), str(tmp_path / "h.key"))
    return ctx


class _DisplayServer:
    """A stand-in remote Display: one TLS accept, ReadyMessage, capture Connect."""

    def __init__(
        self,
        ctx: ssl.SSLContext,
        bind_host: str = "127.0.0.1",
        before_ready: Callable[[], None] = lambda: None,
    ) -> None:
        self._before_ready = before_ready
        family = socket.AF_INET6 if ":" in bind_host else socket.AF_INET
        self._ctx = ctx
        self._lsock = socket.socket(family, socket.SOCK_STREAM)
        self._lsock.bind((bind_host, 0))
        self._lsock.listen(1)
        self.port = int(self._lsock.getsockname()[1])
        self.received: list[Message] = []
        self._conns: list[ssl.SSLSocket] = []
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _serve(self) -> None:
        try:
            raw, _ = self._lsock.accept()
            tls = self._ctx.wrap_socket(raw, server_side=True)
        except (OSError, ssl.SSLError):
            return
        self._conns.append(tls)
        self._before_ready()
        send_message(tls, ReadyMessage())
        msg = recv_message(tls, CLIENT_VOCABULARY, timeout=5.0)
        if msg is not None:
            self.received.append(msg)

    def close(self) -> None:
        self._thread.join(timeout=5.0)
        for c in self._conns:
            c.close()
        self._lsock.close()


def _ipv6_loopback_available() -> bool:
    """Return whether ``::1`` can be bound -- CI runners without IPv6 skip."""
    if not socket.has_ipv6:
        return False
    # A kernel built without IPv6 refuses the socket itself, not just the bind.
    try:
        probe = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    except OSError:
        return False
    try:
        probe.bind(("::1", 0))
    except OSError:
        return False
    finally:
        probe.close()
    return True


class TestVerificationGuard:
    """DES-090 boundary: the dialer refuses a context that skips verification,
    so MITM protection is structural, not a property of the call site."""

    def test_a_context_without_check_hostname_is_refused(self, tmp_path: Path) -> None:
        ca = CertificateAuthority.create()
        ctx = _hub_context(ca, tmp_path)
        ctx.check_hostname = False
        with pytest.raises(ValueError, match="check_hostname"):
            CrossHostConnector(host="localhost", port=1, ssl_context=ctx, name="h")

    def test_a_context_that_skips_peer_verification_is_refused(
        self, tmp_path: Path
    ) -> None:
        ca = CertificateAuthority.create()
        ctx = _hub_context(ca, tmp_path)
        ctx.check_hostname = False  # required before verify_mode may be lowered
        ctx.verify_mode = ssl.CERT_NONE
        with pytest.raises(ValueError, match="CERT_REQUIRED"):
            CrossHostConnector(host="localhost", port=1, ssl_context=ctx, name="h")


class TestCrossHostConnect:
    def test_a_trusted_hub_completes_the_handshake(self, tmp_path: Path) -> None:
        ca = CertificateAuthority.create()
        server = _DisplayServer(_display_context(ca, tmp_path))
        server.start()
        connector = CrossHostConnector(
            host="localhost",
            port=server.port,
            ssl_context=_hub_context(ca, tmp_path),
            name="lux-mcp",
        )
        try:
            result = connector.dial(connect_timeout=5.0)
            server.close()
            assert isinstance(result.ready, ReadyMessage)
            assert result.endpoint == f"localhost:{server.port}"
            assert len(server.received) == 1
            connect = server.received[0]
            assert isinstance(connect, ConnectMessage)
            assert connect.kind == "hub"  # never "test" cross-host (T6)
            assert connect.hub_id == HubId.current().wire_token
            result.sock.close()
        finally:
            server.close()

    def test_the_dialed_socket_carries_a_send_timeout(self, tmp_path: Path) -> None:
        """A stalled Display must not wedge the Hub's sends: SO_SNDTIMEO is set
        on the connected socket, exactly as the AF_UNIX leg bounds its sends."""
        ca = CertificateAuthority.create()
        server = _DisplayServer(_display_context(ca, tmp_path))
        server.start()
        connector = CrossHostConnector(
            host="localhost",
            port=server.port,
            ssl_context=_hub_context(ca, tmp_path),
            name="lux-mcp",
        )
        try:
            result = connector.dial(connect_timeout=5.0)
            server.close()
            raw = result.sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, 16)
            seconds, _micros = struct.unpack("ll", raw)
            assert seconds > 0  # a real send-timeout ceiling, not the default 0
            result.sock.close()
        finally:
            server.close()

    def test_dial_cross_host_builds_a_connectable_display_link(
        self, tmp_path: Path
    ) -> None:
        ca = CertificateAuthority.create()
        server = _DisplayServer(_display_context(ca, tmp_path))
        server.start()
        link = CrossHostEndpoint(
            "localhost", server.port, _hub_context(ca, tmp_path)
        ).dial(name="lux-mcp")
        try:
            link.connect()
            assert link.is_connected
            server.close()
            assert isinstance(generation_of(link).ready, ReadyMessage)
            assert [type(m).__name__ for m in server.received] == ["ConnectMessage"]
        finally:
            link.close()
            server.close()

    @pytest.mark.skipif(
        not _ipv6_loopback_available(), reason="no IPv6 loopback on this host"
    )
    def test_an_ipv6_display_is_reachable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """getaddrinfo/AF_UNSPEC lets the Hub dial an IPv6-only Display. The
        server binds ``::1`` only and ``localhost`` resolves to 127.0.0.1 first,
        then ``::1``, so the connection succeeds solely because the dialer moves
        past the refused IPv4 address to the IPv6 one. The resolver answer is
        fixed here because many hosts files map ``localhost`` to 127.0.0.1 alone."""
        ca = CertificateAuthority.create()
        server = _DisplayServer(_display_context(ca, tmp_path), bind_host="::1")
        server.start()
        real_getaddrinfo = socket.getaddrinfo
        requested_families: list[object] = []
        dialed_families: list[int] = []

        def resolve(host: str, port: int, *args: object, **kwargs: object) -> object:
            if host != "localhost":
                return real_getaddrinfo(host, port, *args, **kwargs)  # type: ignore[arg-type]
            requested_families.append(kwargs.get("family", args[0] if args else 0))
            stream = socket.SOCK_STREAM
            return [
                (socket.AF_INET, stream, 6, "", ("127.0.0.1", port)),
                (socket.AF_INET6, stream, 6, "", ("::1", port, 0, 0)),
            ]

        class RecordingSocket(socket.socket):
            """Record the family of each socket the dialer opens."""

            def __init__(
                self, family: int = -1, *args: object, **kwargs: object
            ) -> None:
                if kwargs.get("fileno") is None:
                    dialed_families.append(family)
                super().__init__(family, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(socket, "getaddrinfo", resolve)
        monkeypatch.setattr(socket, "socket", RecordingSocket)
        connector = CrossHostConnector(
            host="localhost",
            port=server.port,
            ssl_context=_hub_context(ca, tmp_path),
            name="lux-mcp",
        )
        try:
            result = connector.dial(connect_timeout=5.0)
            server.close()
            assert isinstance(result.ready, ReadyMessage)
            assert len(server.received) == 1
            assert requested_families == [0]  # AF_UNSPEC: every family offered
            assert dialed_families == [socket.AF_INET, socket.AF_INET6]
            result.sock.close()
        finally:
            server.close()


class TestNameLookupOrder:
    """The Display waits for Connect from the moment it sends Ready, and a name
    lookup can take seconds, so it has to be over before the Hub dials."""

    @pytest.fixture
    def events(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        """Record name lookups; the stand-in Display records its Ready."""
        seen: list[str] = []

        def lookup() -> str:
            seen.append("lookup")
            return "hub1.example.com"

        monkeypatch.setattr(socket, "getfqdn", lookup)
        return seen

    def test_the_cross_host_leg_looks_up_before_ready(
        self, tmp_path: Path, events: list[str]
    ) -> None:
        ca = CertificateAuthority.create()
        server = _DisplayServer(
            _display_context(ca, tmp_path),
            before_ready=lambda: events.append("ready"),
        )
        server.start()
        connector = CrossHostConnector(
            host="localhost",
            port=server.port,
            ssl_context=_hub_context(ca, tmp_path),
            name="lux-mcp",
        )
        try:
            connector.dial(connect_timeout=5.0).sock.close()
        finally:
            server.close()
        assert events == ["lookup", "ready"]

    def test_the_local_leg_looks_up_before_ready(self, events: list[str]) -> None:
        path = Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            listener.listen(1)
            listener.settimeout(5.0)

            def serve() -> None:
                peer, _ = listener.accept()
                with peer:
                    events.append("ready")
                    send_message(peer, ReadyMessage())
                    recv_message(peer, CLIENT_VOCABULARY, timeout=5.0)

            display = threading.Thread(target=serve, daemon=True)
            display.start()
            connector = HandshakeConnector(
                name="lux-mcp", kind="hub", socket_path=path, auto_spawn=False
            )
            connector.dial(5.0).sock.close()
            display.join(timeout=5.0)
        assert events == ["lookup", "ready"]


class TestCrossHostFailure:
    def test_an_untrusted_hub_certificate_is_rejected(self, tmp_path: Path) -> None:
        """A Hub whose leaf a different CA signed cannot complete the mTLS
        handshake -- dial fails loud, no half-open connection escapes."""
        ca = CertificateAuthority.create()
        other = CertificateAuthority.create()  # the Hub's leaf chains to this
        server = _DisplayServer(_display_context(ca, tmp_path))
        server.start()
        connector = CrossHostConnector(
            host="localhost",
            port=server.port,
            ssl_context=_hub_context(other, tmp_path),
            name="lux-mcp",
        )
        try:
            with pytest.raises(DisplayNotConnectedError):
                connector.dial(connect_timeout=5.0)
            server.close()
            assert server.received == []  # no ConnectMessage ever accepted
        finally:
            server.close()

    def test_a_refusal_read_after_connect_is_a_refused_connection(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        # TLS 1.3 reports a refused client certificate on the first read, after
        # connect() has already succeeded.
        ca = CertificateAuthority.create()
        listener = LoopbackListener(CrossHostListener(_display_context(ca, tmp_path)))
        hub = _hub_context(CertificateAuthority.create(), tmp_path)
        hub.load_verify_locations(cadata=ca.trust_anchor().bundle_pem().decode())
        connector = CrossHostConnector(
            host="localhost", port=listener.port, ssl_context=hub, name="lux-mcp"
        )
        display = threading.Thread(
            target=lambda: [listener.pump_until_settled() for _ in range(2)]
        )
        display.start()
        try:
            for _ in range(2):
                with pytest.raises(DisplayNotConnectedError) as refusal:
                    connector.dial(connect_timeout=5.0)
                assert f"localhost:{listener.port}" in str(refusal.value)
                assert "refused" in str(refusal.value)
                assert "alert" in str(refusal.value)
        finally:
            display.join(10)
            listener.shutdown()
        warnings = [
            r for r in caplog.records if r.name.endswith("cross_host_connector")
        ]
        assert [r.levelname for r in warnings if r.levelno >= 30] == ["WARNING"]
        assert all(r.exc_info is None for r in warnings)

    def test_a_brief_success_does_not_renew_the_refusal_warning(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        ca = CertificateAuthority.create()
        display = _RemoteDisplay(ca, tmp_path)
        hub = display.hub_context
        good = (str(tmp_path / "h.crt"), str(tmp_path / "h.key"))
        key_pair, leaf = CertificateAuthority.create().issue_leaf("hub1.example.com")
        (tmp_path / "bad.crt").write_bytes(leaf.to_pem())
        (tmp_path / "bad.key").write_bytes(key_pair.to_pem())
        connector = CrossHostConnector(
            host="localhost",
            port=display.port,
            ssl_context=hub,
            name="lux-hub-terminal",
            kind="terminal",
        )

        def refused() -> None:
            hub.load_cert_chain(str(tmp_path / "bad.crt"), str(tmp_path / "bad.key"))
            serving = threading.Thread(
                target=lambda: display._listener.pump_until_settled(rounds=2_000)
            )
            serving.start()
            with pytest.raises(DisplayNotConnectedError):
                connector.dial(connect_timeout=5.0)
            serving.join(10)

        try:
            refused()
            hub.load_cert_chain(*good)
            serving = threading.Thread(target=display.next_hub)
            serving.start()
            connector.dial(connect_timeout=5.0).sock.close()
            serving.join(10)
            refused()
        finally:
            display.close()
        warnings = [
            r
            for r in caplog.records
            if r.name.endswith("cross_host_connector") and r.levelno >= 30
        ]
        assert len(warnings) == 1

    def test_an_unreachable_endpoint_fails_loud(self, tmp_path: Path) -> None:
        ca = CertificateAuthority.create()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            dead_port = int(probe.getsockname()[1])  # closed once the with exits
        connector = CrossHostConnector(
            host="127.0.0.1",
            port=dead_port,
            ssl_context=_hub_context(ca, tmp_path),
            name="lux-mcp",
        )
        with pytest.raises(DisplayNotConnectedError):
            connector.dial(connect_timeout=2.0)

    def test_a_failed_dial_leaks_no_socket(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Every socket the dialer opens is closed before dial raises -- a
        failed handshake or connect must not leak an fd."""
        opened: list[socket.socket] = []
        real_socket = socket.socket

        def _tracking_socket(*args: int) -> socket.socket:
            sock = real_socket(*args)
            opened.append(sock)
            return sock

        monkeypatch.setattr(
            "punt_lux.hub.cross_host_connector.socket.socket", _tracking_socket
        )
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            dead_port = int(probe.getsockname()[1])
        connector = CrossHostConnector(
            host="127.0.0.1",
            port=dead_port,
            ssl_context=_hub_context(ca := CertificateAuthority.create(), tmp_path),
            name="lux-mcp",
        )
        assert ca is not None
        with pytest.raises(DisplayNotConnectedError):
            connector.dial(connect_timeout=2.0)
        assert opened, "the dialer opened at least one socket"
        assert all(s.fileno() == -1 for s in opened)  # every one was closed


def _liveness_of(sock: socket.socket) -> list[int]:
    """Read back idle, interval, probes and (Linux) the unacknowledged limit."""
    names = (0x10, 0x101, 0x102) if sys.platform == "darwin" else (4, 5, 6, 18)
    return [sock.getsockopt(socket.IPPROTO_TCP, name) for name in names]


_EXPECTED_LIVENESS = [10, 5, 4] if sys.platform == "darwin" else [10, 5, 4, 30_000]


class TestPeerLiveness:
    @pytest.mark.parametrize("leg", ["scene", "terminal"])
    def test_both_hub_sockets_notice_a_silent_peer(
        self, tmp_path: Path, leg: str
    ) -> None:
        ca = CertificateAuthority.create()
        server = _DisplayServer(_display_context(ca, tmp_path))
        server.start()
        endpoint = CrossHostEndpoint(
            "localhost", server.port, _hub_context(ca, tmp_path)
        )
        dialer = (
            endpoint.scene_dialer("lux-mcp")
            if leg == "scene"
            else endpoint.terminal_dialer()
        )
        try:
            with dialer.dial(5.0).sock as sock:
                assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) != 0
                assert _liveness_of(sock) == _EXPECTED_LIVENESS
        finally:
            server.close()

    def test_the_local_socket_is_left_alone(self) -> None:
        path = Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            listener.listen(1)
            listener.settimeout(5.0)

            def serve() -> None:
                peer, _ = listener.accept()
                with peer:
                    send_message(peer, ReadyMessage())
                    recv_message(peer, CLIENT_VOCABULARY, timeout=5.0)

            display = threading.Thread(target=serve, daemon=True)
            display.start()
            connector = HandshakeConnector(
                name="lux-mcp", kind="hub", socket_path=path, auto_spawn=False
            )
            with connector.dial(5.0).sock as sock:
                assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) == 0
            display.join(timeout=5.0)


def _reset(sock: socket.socket) -> None:
    """Abort the link, so the Hub's kernel reports an error rather than an EOF."""
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    sock.close()


class _RemoteDisplay:
    """The real cross-host listener, answering a Hub's dials one at a time."""

    def __init__(self, ca: CertificateAuthority, tmp_path: Path) -> None:
        context = _display_context(ca, tmp_path)
        self._listener = LoopbackListener(CrossHostListener(context))
        self._accepted: list[ssl.SSLSocket] = []
        self.port = self._listener.port
        self.hub_context = _hub_context(ca, tmp_path)
        self.endpoint = CrossHostEndpoint("localhost", self.port, self.hub_context)

    def next_hub(self) -> ssl.SSLSocket:
        """Accept one dial and run the Ready/Connect exchange on it."""
        ready = self._listener.pump_until_settled(rounds=2_000).ready
        assert ready, "the Hub never dialled"
        sock = ready[0]
        self._accepted.append(sock)
        sock.settimeout(5.0)
        send_message(sock, ReadyMessage())
        assert recv_message(sock, CLIENT_VOCABULARY, timeout=5.0) is not None
        return sock

    def next_terminal(self) -> ssl.SSLSocket:
        sock = self.next_hub()
        reply = json.dumps({"type": "accepted"}).encode()
        sock.sendall(struct.pack(HEADER_FORMAT, len(reply)) + reply)
        return sock

    def close(self) -> None:
        for sock in self._accepted:
            sock.close()
        self._listener.shutdown()


class TestALostLink:
    """What follows once the kernel reports a link lost, however it learned that."""

    def test_the_terminal_tunnel_redials_by_itself(self, tmp_path: Path) -> None:
        display = _RemoteDisplay(CertificateAuthority.create(), tmp_path)
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        loop = asyncio.new_event_loop()
        stop = asyncio.Event()

        async def serve() -> None:
            tunnel = TerminalTunnel(
                display.endpoint.terminal_dialer(), root / "pty.sock"
            )
            async with tunnel.running():
                await stop.wait()

        hub = threading.Thread(target=loop.run_until_complete, args=(serve(),))
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as daemon:
                daemon.bind(str(root / "pty.sock"))
                daemon.listen(2)
                daemon.settimeout(5.0)
                hub.start()
                first = display.next_terminal()
                first.sendall(b"before")
                shell, _ = daemon.accept()
                with shell:
                    assert shell.recv(16) == b"before"
                    _reset(first)
                    second = display.next_terminal()
                second.sendall(b"after")
                shell, _ = daemon.accept()
                with shell:
                    assert shell.recv(16) == b"after"
        finally:
            loop.call_soon_threadsafe(stop.set)
            hub.join(10)
            loop.close()
            display.close()
            shutil.rmtree(root, ignore_errors=True)

    def test_the_scene_link_is_replaced_at_the_next_connect(
        self, tmp_path: Path
    ) -> None:
        # The test resets the link itself, so this covers only what follows a
        # reported loss. That a silent peer gets reported is TestPeerLiveness's.
        display = _RemoteDisplay(CertificateAuthority.create(), tmp_path)
        link = display.endpoint.dial(name="lux-mcp")
        accepted: list[ssl.SSLSocket] = []

        def connect() -> None:
            server = threading.Thread(
                target=lambda: accepted.append(display.next_hub())
            )
            server.start()
            link.connect(listen=True)
            server.join(10)

        try:
            connect()
            _reset(accepted[0])
            assert until(lambda: not link.is_connected, 5.0)
            connect()
            assert len(accepted) == 2
            assert link.is_connected
        finally:
            link.close()
            display.close()


class TestADisplayThatKeepsClosing:
    """A Display that refuses a Hub's name accepts the Connect, then closes."""

    @staticmethod
    def _dial_and_be_closed(
        display: _RemoteDisplay, connector: CrossHostConnector
    ) -> None:
        closed: list[ssl.SSLSocket] = []

        def serve() -> None:
            sock = display.next_hub()
            sock.close()
            closed.append(sock)

        server = threading.Thread(target=serve)
        server.start()
        try:
            connector.dial(connect_timeout=5.0).sock.close()
        finally:
            server.join(10)
        assert closed

    @staticmethod
    def _connector(display: _RemoteDisplay, now: list[float]) -> CrossHostConnector:
        return CrossHostConnector(
            host="localhost",
            port=display.port,
            ssl_context=display.hub_context,
            name="lux-mcp",
            clock=lambda: now[0],
        )

    def test_immediate_closes_are_explained_once_and_backed_off(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        display = _RemoteDisplay(CertificateAuthority.create(), tmp_path)
        now = [100.0]
        connector = self._connector(display, now)
        held: list[str] = []
        try:
            for _ in range(3):
                self._dial_and_be_closed(display, connector)
                now[0] += 0.2
            for _ in range(4):
                with pytest.raises(DisplayNotConnectedError) as refusal:
                    connector.dial(connect_timeout=5.0)
                held.append(str(refusal.value))
                now[0] += 0.2
                if "refused this Hub" not in held[-1]:
                    break
            for _ in range(3):
                now[0] += 60.0
                self._dial_and_be_closed(display, connector)
                now[0] += 0.2
                with pytest.raises(DisplayNotConnectedError):
                    connector.dial(connect_timeout=5.0)
        finally:
            display.close()
        assert HubId.current().hostname in held[0]
        assert "certificate" in held[0]
        hints = [
            r.getMessage()
            for r in caplog.records
            if r.levelno >= 30 and "refused this Hub" in r.getMessage()
        ]
        assert len(hints) == 1

    def test_a_connection_that_lasted_is_redialled_at_once(
        self, tmp_path: Path
    ) -> None:
        display = _RemoteDisplay(CertificateAuthority.create(), tmp_path)
        now = [100.0]
        connector = self._connector(display, now)
        try:
            for _ in range(5):
                self._dial_and_be_closed(display, connector)
                now[0] += 30.0
        finally:
            display.close()

    def test_a_terminal_link_is_never_paced(self, tmp_path: Path) -> None:
        # Each terminal session ends its link, so quick redials are its normal use.
        display = _RemoteDisplay(CertificateAuthority.create(), tmp_path)
        connector = CrossHostConnector(
            host="localhost",
            port=display.port,
            ssl_context=display.hub_context,
            name="lux-hub-terminal",
            kind="terminal",
        )
        try:
            for _ in range(5):
                self._dial_and_be_closed(display, connector)
        finally:
            display.close()


def test_the_dialled_handshake_runs_under_the_residue_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    guard = MagicMock()
    guard.__exit__.return_value = None
    monkeypatch.setattr(cross_host_connector, "TLS_CALL", guard, raising=False)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        dead_port = int(probe.getsockname()[1])
    ca = CertificateAuthority.create()
    connector = CrossHostConnector(
        host="127.0.0.1",
        port=dead_port,
        ssl_context=_hub_context(ca, tmp_path),
        name="lux-mcp",
    )

    with pytest.raises(DisplayNotConnectedError):
        connector.dial(connect_timeout=2.0)

    assert guard.__exit__.call_args.args[0] is ConnectionRefusedError
