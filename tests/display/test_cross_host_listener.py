"""CrossHostListener -- accept/handshake/deadline/drop over real TCP+TLS.

Drives a real ``ssl.SSLContext`` handshake over TCP loopback with material
from ``punt_lux.trust`` (W7) rather than asserting on ``cryptography``
objects alone -- OpenSSL's handshake is what actually proves the extension
set and the AuthorityKeyIdentifier chain are correct (system.tex
§"Trust Anchor Providers"). The client side of every handshake runs on a
background thread: a blocking client ``connect()`` performs its TLS
handshake synchronously and needs a concurrently-pumped server on the
other end, exactly as a real Hub's connect would meet the Display's
non-blocking, per-frame-pumped accept loop.
"""

from __future__ import annotations

import logging
import os
import select
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Self, final
from unittest.mock import MagicMock

import pytest

from punt_lux.display import cross_host_listener
from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.display.luxd_display import DisplayEntryPoint
from punt_lux.trust import CertificateAuthority
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.kernel.test_tls_residue import TlsLinks

if TYPE_CHECKING:
    from punt_lux.trust import KeyPair, LeafCertificate


@final
class _FakeClock:
    """A deterministic, test-advanced substitute for ``time.monotonic``.

    Deadline math (``pump_ready``'s expiry check, ``accept_pending``'s
    deadline stamp) reads this instead of the wall clock, so a deadline
    test asserts state transitions the test itself controls rather than
    racing real ``time.sleep`` against real elapsed time.
    """

    _now: float
    __slots__ = ("_now",)

    def __new__(cls, start: float = 1_000.0) -> Self:
        self = super().__new__(cls)
        self._now = start
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


# ---------------------------------------------------------------------------
# Helpers -- real mTLS material over TCP loopback
# ---------------------------------------------------------------------------


def _server_context(ca: CertificateAuthority, tmp_path: Path) -> ssl.SSLContext:
    """Build the Display's server-side context: requires a client cert
    signed by ``ca``, and presents its own leaf for that same CA."""
    context = ca.trust_anchor().build_ssl_context(purpose=ssl.Purpose.CLIENT_AUTH)
    key_pair, leaf = ca.issue_leaf("display.example.com")
    cert_path, key_path = tmp_path / "server.crt", tmp_path / "server.key"
    cert_path.write_bytes(leaf.to_pem())
    key_path.write_bytes(key_pair.to_pem())
    context.load_cert_chain(str(cert_path), str(key_path))
    return context


def _client_context(
    ca: CertificateAuthority, tmp_path: Path, leaf: tuple[KeyPair, LeafCertificate]
) -> ssl.SSLContext:
    """Build a Hub's client-side context: verifies the Display's leaf against
    ``ca`` and presents its own ``leaf`` for mutual authentication."""
    context = ca.trust_anchor().build_ssl_context(purpose=ssl.Purpose.SERVER_AUTH)
    context.check_hostname = False  # loopback test host never matches a SAN
    key_pair, cert = leaf
    cert_path, key_path = tmp_path / "client.crt", tmp_path / "client.key"
    cert_path.write_bytes(cert.to_pem())
    key_path.write_bytes(key_pair.to_pem())
    context.load_cert_chain(str(cert_path), str(key_path))
    return context


def _no_cert_client_context(ca: CertificateAuthority) -> ssl.SSLContext:
    """A client context that verifies the server but presents no certificate."""
    context = ca.trust_anchor().build_ssl_context(purpose=ssl.Purpose.SERVER_AUTH)
    context.check_hostname = False
    return context


def _connect_in_background(
    ctx: ssl.SSLContext, port: int
) -> tuple[threading.Thread, list[ssl.SSLSocket | BaseException]]:
    """Run a blocking client TLS connect on a background thread.

    A client-side ``connect()`` performs its handshake synchronously and
    blocks until the server responds, so it must run concurrently with the
    server's own non-blocking accept/pump loop rather than before it.
    Returns the thread and a one-element result list the caller polls: the
    connected socket on success, or the raised exception on failure/reset.
    """
    result: list[ssl.SSLSocket | BaseException] = []

    def _run() -> None:
        try:
            client = ctx.wrap_socket(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            client.connect(("127.0.0.1", port))
            result.append(client)
        except (OSError, ssl.SSLError) as exc:
            result.append(exc)

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    return thread, result


def _pump_until_ready_or_dropped(
    listener: CrossHostListener, *, rounds: int = 400, delay: float = 0.005
) -> list[ssl.SSLSocket]:
    """Drive accept/pump for up to ``rounds`` frames; return newly-ready sockets.

    Mirrors the render loop's own per-frame cadence (accept, then pump, once
    per iteration). Stops early once nothing is pending and nothing became
    ready -- the connecting client either succeeded, was rejected, or has
    not reached the listener yet.
    """
    for _ in range(rounds):
        listener.accept_pending()
        ready = listener.pump_ready()
        if ready:
            return ready
        if listener.pending_count == 0:
            time.sleep(delay)  # give a not-yet-arrived connect another chance
        time.sleep(delay)
    return []


def _accept_one(listener: CrossHostListener, *, timeout: float = 2.0) -> None:
    """Call ``accept_pending`` once the listener's socket reports a waiting peer.

    ``accept_pending`` polls with a zero timeout, so a ``connect()`` followed
    straight away by one call can beat the kernel's loopback delivery and see
    nothing. Waiting for readability first makes the single accept
    deterministic without asserting on elapsed time.
    """
    sock = listener.server_sock
    assert sock is not None
    readable, _, _ = select.select([sock], [], [], timeout)
    assert readable, "no peer reached the listening socket"
    listener.accept_pending()


def _private_env(home: Path) -> dict[str, str]:
    """Return a child environment holding nothing of this process's secrets.

    A failing ``subprocess.run`` prints its ``env`` in the traceback.
    """
    inherited = {k: os.environ[k] for k in ("PATH", "TMPDIR") if k in os.environ}
    return {**inherited, "HOME": str(home)}


def _free_port() -> int:
    """Return an ephemeral port the OS has not yet assigned to anyone else."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestVerifyModeGuard:
    """DES-090 boundary: the listener refuses a context that would admit a peer
    without a client certificate, so mutual auth is structural (T1), not a
    property of whoever built the context."""

    def test_a_non_cert_required_context_is_refused(self, tmp_path: Path) -> None:
        ca = CertificateAuthority.create()
        ctx = _server_context(ca, tmp_path)
        ctx.verify_mode = ssl.CERT_OPTIONAL
        with pytest.raises(ValueError, match="CERT_REQUIRED"):
            CrossHostListener(ctx)


class TestSetup:
    def test_setup_binds_and_listens(self, tmp_path: Path) -> None:
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        try:
            listener.setup("127.0.0.1", _free_port())
            assert listener.server_sock is not None
        finally:
            listener.shutdown()

    def test_a_busy_port_is_retried_until_it_is_free(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        ca = CertificateAuthority.create()
        clock = _FakeClock()
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = int(blocker.getsockname()[1])
        listener = CrossHostListener(_server_context(ca, tmp_path), clock=clock)
        try:
            with caplog.at_level(logging.INFO):
                listener.setup("127.0.0.1", port)
                listener.log_bound_address()
                for _ in range(4):
                    clock.advance(5.0)
                    listener.accept_pending()
                before = listener.server_sock
                assert before is None
                blocker.close()
                clock.advance(5.0)
                listener.accept_pending()
                listener.accept_pending()
            assert listener.server_sock is not None
        finally:
            blocker.close()
            listener.shutdown()
        warnings = [r.getMessage() for r in caplog.records if r.levelno == 30]
        waiting = [m for m in warnings if "retrying" in m]
        assert len(waiting) == 1
        assert f"127.0.0.1 port {port}" in waiting[0]
        assert caplog.text.count(f"listening on 127.0.0.1 port {port}") == 1

    def test_a_bind_the_process_may_not_make_still_fails_with_the_address(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(_self: socket.socket, _address: object) -> None:
            raise PermissionError(13, "Permission denied")

        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        monkeypatch.setattr(socket.socket, "bind", refuse)
        with pytest.raises(PermissionError, match=r"127\.0\.0\.1 port 443"):
            listener.setup("127.0.0.1", 443)

    def test_setup_closes_a_prior_listening_socket_before_rebinding(
        self, tmp_path: Path
    ) -> None:
        """A second setup() must not leave the first socket bound and exposed
        underneath the new one -- it closes the old fd first."""
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        try:
            listener.setup("127.0.0.1", _free_port())
            first_sock = listener.server_sock
            assert first_sock is not None
            assert first_sock.fileno() >= 0

            listener.setup("127.0.0.1", _free_port())

            assert first_sock.fileno() == -1  # the old socket was actually closed
            assert listener.server_sock is not None
            assert listener.server_sock is not first_sock
        finally:
            listener.shutdown()


class TestBoundAddressReport:
    def test_a_loopback_bind_is_logged_and_warned_about(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            with caplog.at_level(logging.INFO):
                listener.log_bound_address()
        finally:
            listener.shutdown()
        assert f"listening on 127.0.0.1 port {port}" in caplog.text
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert ["is loopback" in r.getMessage() for r in warnings] == [True]

    def test_a_reachable_bind_is_logged_without_a_warning(
        self,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        try:
            listener.setup("127.0.0.1", _free_port())

            # No test may bind a reachable address, so the socket reports one.
            def reachable(_self: socket.socket) -> tuple[str, int]:
                return ("10.1.2.3", 8431)

            with monkeypatch.context() as patch, caplog.at_level(logging.INFO):
                patch.setattr(socket.socket, "getsockname", reachable)
                listener.log_bound_address()
        finally:
            listener.shutdown()
        assert "listening on 10.1.2.3 port 8431" in caplog.text
        assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []

    def test_the_executable_writes_the_bound_address_to_its_log(
        self, tmp_path: Path
    ) -> None:
        """Run ``main`` in its own process: logging is configured only there."""
        material = MtlsMaterial(tmp_path)
        anchor = tmp_path / "ca.pem"
        anchor.write_bytes(material.ca.trust_anchor().bundle_pem())
        cert, key = material.write_pair(*material.issue("localhost"))
        port = _free_port()
        boot = (
            "from unittest.mock import patch\n"
            "from punt_lux.display.luxd_display import DisplayEntryPoint\n"
            "with patch('punt_lux.display.luxd_display.DisplayProcess'):\n"
            "    DisplayEntryPoint.main()\n"
        )
        argv = [sys.executable, "-c", boot, "--display-tls-host", "127.0.0.1"]
        argv += ["--display-tls-port", str(port), "--display-tls-ca", str(anchor)]
        argv += ["--display-tls-cert", str(cert), "--display-tls-key", str(key)]
        env = _private_env(tmp_path)
        subprocess.run(argv, env=env, check=True, timeout=60)
        log = (tmp_path / ".punt-labs/lux/logs/lux.log").read_text()
        assert f"listening on 127.0.0.1 port {port}" in log
        assert "is loopback" in log

    def test_the_executable_starts_when_its_address_is_absent(
        self, tmp_path: Path
    ) -> None:
        material = MtlsMaterial(tmp_path)
        anchor = tmp_path / "ca.pem"
        anchor.write_bytes(material.ca.trust_anchor().bundle_pem())
        cert, key = material.write_pair(*material.issue("localhost"))
        boot = (
            "from unittest.mock import patch\n"
            "from punt_lux.display.luxd_display import DisplayEntryPoint\n"
            "with patch('punt_lux.display.luxd_display.DisplayProcess'):\n"
            "    DisplayEntryPoint.main()\n"
        )
        argv = [sys.executable, "-c", boot, "--display-tls-host", "10.254.253.252"]
        argv += ["--display-tls-port", "8431", "--display-tls-ca", str(anchor)]
        argv += ["--display-tls-cert", str(cert), "--display-tls-key", str(key)]
        env = _private_env(tmp_path)
        subprocess.run(argv, env=env, check=True, timeout=60)
        log = (tmp_path / ".punt-labs/lux/logs/lux.log").read_text()
        assert "cannot listen on 10.254.253.252 port 8431" in log

    def test_the_executable_refuses_to_start_with_an_exposed_key(
        self, tmp_path: Path
    ) -> None:
        material = MtlsMaterial(tmp_path)
        anchor = tmp_path / "ca.pem"
        anchor.write_bytes(material.ca.trust_anchor().bundle_pem())
        cert, key = material.write_pair(*material.issue("localhost"))
        key.chmod(0o644)
        argv = [sys.executable, "-m", "punt_lux.display"]
        argv += ["--display-tls-host", "127.0.0.1"]
        argv += ["--display-tls-port", str(_free_port())]
        argv += ["--display-tls-ca", str(anchor)]
        argv += ["--display-tls-cert", str(cert), "--display-tls-key", str(key)]
        env = _private_env(tmp_path)
        run = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60)
        assert run.returncode == 2
        assert f"chmod 600 {key}" in run.stderr


class TestHandshakeSuccess:
    def test_a_valid_client_certificate_completes_the_handshake(
        self, tmp_path: Path
    ) -> None:
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        client_ctx = _client_context(ca, tmp_path, ca.issue_leaf("hub1.example.com"))
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            thread, result = _connect_in_background(client_ctx, port)
            try:
                ready = _pump_until_ready_or_dropped(listener)
                thread.join(timeout=5.0)
                assert not thread.is_alive()
                assert len(ready) == 1
                assert listener.pending_count == 0
                assert result and isinstance(result[0], ssl.SSLSocket)
            finally:
                if result and isinstance(result[0], ssl.SSLSocket):
                    result[0].close()
        finally:
            listener.shutdown()

    def test_the_pending_set_is_empty_once_no_connection_is_outstanding(
        self, tmp_path: Path
    ) -> None:
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        try:
            listener.setup("127.0.0.1", _free_port())
            listener.accept_pending()  # nothing connected -- must not block or raise
            assert listener.pending_count == 0
            assert listener.pump_ready() == []
        finally:
            listener.shutdown()


def _verified_pair(
    listener: CrossHostListener,
    client_context: ssl.SSLContext,
    port: int,
    stack: ExitStack,
) -> tuple[ssl.SSLSocket, ssl.SSLSocket]:
    thread, result = _connect_in_background(client_context, port)
    ready = _pump_until_ready_or_dropped(listener)
    thread.join(timeout=5.0)
    assert not thread.is_alive()
    assert result and isinstance(result[0], ssl.SSLSocket), result
    client = stack.enter_context(result[0])
    assert len(ready) == 1
    peer = stack.enter_context(ready[0])
    peer.settimeout(2.0)
    return client, peer


def test_saved_remote_bind_and_certificate_reload_leave_local_peer_open(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    material = MtlsMaterial(tmp_path)
    clock = _FakeClock()
    listener = CrossHostListener(material.server_context(), clock=clock)
    client_ctx = _client_context(material.ca, tmp_path, material.issue("hub.test"))
    endpoint = tmp_path / "display.json"
    (tmp_path / "ca.pem").write_bytes(material.ca.trust_anchor().bundle_pem())
    with ExitStack() as stack:
        stack.callback(listener.shutdown)
        listener.setup("127.0.0.1", 0)
        listener.watch_remote(tmp_path)
        primary = listener.server_sock
        assert primary is not None
        local_port = int(primary.getsockname()[1])
        local, peer = _verified_pair(listener, client_ctx, local_port, stack)
        local.sendall(b"before")
        assert peer.recv(64) == b"before"

        endpoint.write_text("not JSON")
        clock.advance(0.5)
        listener.accept_pending()
        clock.advance(0.5)
        listener.accept_pending()
        assert caplog.text.count("invalid JSON") == 1

        remote_port = _free_port()
        endpoint.write_text(f'{{"host":"127.0.0.1","port":{remote_port}}}')
        cert, key = material.write_pair(*material.issue("remote-display.test"))
        cert.replace(tmp_path / "display.pem")
        key.replace(tmp_path / "display.key")
        clock.advance(0.5)
        listener.accept_pending()
        remote, _ = _verified_pair(listener, client_ctx, remote_port, stack)
        remote_der = remote.getpeercert(binary_form=True)
        assert remote_der != local.getpeercert(binary_form=True)
        assert listener.server_sock is primary

        cert, key = material.write_pair(*material.issue("renewed-display.test"))
        cert.replace(tmp_path / "display.pem")
        key.replace(tmp_path / "display.key")
        clock.advance(0.5)
        listener.accept_pending()
        renewed, _ = _verified_pair(listener, client_ctx, remote_port, stack)
        assert renewed.getpeercert(binary_form=True) != remote_der
        assert listener.server_sock is primary
        local.sendall(b"after")
        assert peer.recv(64) == b"after"

        listener.shutdown()
        for port in (local_port, remote_port):
            with pytest.raises(ConnectionRefusedError):
                socket.create_connection(("127.0.0.1", port), timeout=2.0)


@pytest.mark.parametrize("explicit", [False, True])
def test_display_startup_binds_saved_remote_only_in_auto_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, explicit: bool
) -> None:
    monkeypatch.setenv("LUX_TRUST_DIR", str(tmp_path))
    for name in ("HOST", "PORT", "CA", "CERT", "KEY"):
        monkeypatch.delenv(f"LUX_DISPLAY_TLS_{name}", raising=False)
    material = MtlsMaterial(tmp_path)
    ca = tmp_path / "ca.pem"
    ca.write_bytes(material.ca.trust_anchor().bundle_pem())
    cert, key = material.write_pair(*material.issue("display.test"))
    cert = cert.replace(tmp_path / "display.pem")
    key = key.replace(tmp_path / "display.key")
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        local_port = int(reserve.getsockname()[1])
        remote_port = _free_port()
    (tmp_path / "loopback.json").write_text(
        f'{{"host":"127.0.0.1","port":{local_port}}}'
    )
    (tmp_path / "display.json").write_text(
        f'{{"host":"127.0.0.1","port":{remote_port}}}'
    )
    args = ["luxd-display"]
    if explicit:
        args += [
            "--display-tls-host",
            "127.0.0.1",
            "--display-tls-port",
            str(local_port),
            "--display-tls-ca",
            str(ca),
            "--display-tls-cert",
            str(cert),
            "--display-tls-key",
            str(key),
        ]
    monkeypatch.setattr(sys, "argv", args)

    def assert_listener(
        _socket: str | None, *, test_auto_click: bool, cross_host: CrossHostListener
    ) -> None:
        assert not test_auto_click
        cross_host.log_bound_address()
        if explicit:
            with pytest.raises(ConnectionRefusedError):
                socket.create_connection(("127.0.0.1", remote_port), timeout=2.0)
        else:
            with socket.create_connection(("127.0.0.1", remote_port), timeout=2.0):
                assert cross_host.server_sock is not None

    serve = MagicMock(side_effect=assert_listener)
    monkeypatch.setattr(DisplayEntryPoint, "serve", serve)
    DisplayEntryPoint.main()
    serve.assert_called_once()


class TestHandshakeRejection:
    def test_a_client_certificate_from_an_untrusted_ca_is_rejected(
        self, tmp_path: Path
    ) -> None:
        """T1: no application byte is ever read from an unverified peer --
        the connection is dropped, never promoted to the ready set."""
        ca = CertificateAuthority.create()
        other_ca = CertificateAuthority.create()  # a different, untrusted CA
        listener = CrossHostListener(_server_context(ca, tmp_path))
        client_ctx = _client_context(
            other_ca, tmp_path, other_ca.issue_leaf("attacker.example.com")
        )
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            thread, result = _connect_in_background(client_ctx, port)
            try:
                ready = _pump_until_ready_or_dropped(listener)
                thread.join(timeout=5.0)
                assert not thread.is_alive()
                assert ready == []
                assert listener.pending_count == 0  # dropped, not stuck pending
                assert result and isinstance(result[0], BaseException)
            finally:
                if result and isinstance(result[0], ssl.SSLSocket):
                    result[0].close()
        finally:
            listener.shutdown()

    def test_a_client_offering_no_certificate_is_rejected(self, tmp_path: Path) -> None:
        """``verify_mode=CERT_REQUIRED`` on the server context enforces this --
        mutual auth is not optional (system.tex "Transport Specification").

        The server-side rejection (asserted below) is the invariant under
        test. Whether the client's own ``connect()`` sees the abort as an
        immediate ``SSLError`` or completes and only fails on first use is a
        client-side TLS record-timing detail, not something this listener
        controls or this test asserts on.
        """
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        client_ctx = _no_cert_client_context(ca)
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            thread, result = _connect_in_background(client_ctx, port)
            try:
                ready = _pump_until_ready_or_dropped(listener)
                thread.join(timeout=5.0)
                assert not thread.is_alive()
                assert ready == []
                assert listener.pending_count == 0  # dropped server-side, never ready
            finally:
                if result and isinstance(result[0], ssl.SSLSocket):
                    result[0].close()
        finally:
            listener.shutdown()


class TestRefusalReport:
    def test_a_refused_peer_is_logged_once_with_address_and_reason(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        ca = CertificateAuthority.create()
        other_ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        client_ctx = _client_context(
            ca, tmp_path, other_ca.issue_leaf("attacker.example.com")
        )
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            for _ in range(3):
                thread, result = _connect_in_background(client_ctx, port)
                _accept_one(listener)
                for _ in range(400):
                    listener.pump_ready()
                    if not listener.pending_count:
                        break
                    time.sleep(0.005)
                thread.join(timeout=5.0)
                if result and isinstance(result[0], ssl.SSLSocket):
                    result[0].close()
        finally:
            listener.shutdown()
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warnings) == 1
        assert "127.0.0.1" in warnings[0].getMessage()
        assert "certificate verify failed" in warnings[0].getMessage()

    def test_a_hub_that_connects_does_not_renew_another_peers_warning(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        ca = CertificateAuthority.create()
        other_ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        refused = _client_context(
            ca, tmp_path, other_ca.issue_leaf("attacker.example.com")
        )
        welcome = _client_context(ca, tmp_path, ca.issue_leaf("hub1.example.com"))
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            for context in (refused, welcome, refused):
                thread, result = _connect_in_background(context, port)
                _accept_one(listener)
                for _ in range(400):
                    listener.pump_ready()
                    if not listener.pending_count:
                        break
                    time.sleep(0.005)
                thread.join(timeout=5.0)
                if result and isinstance(result[0], ssl.SSLSocket):
                    result[0].close()
        finally:
            listener.shutdown()
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warnings) == 1


class TestBoundedDeadline:
    def test_a_stalled_peer_is_dropped_at_its_deadline_not_blocked(
        self, tmp_path: Path
    ) -> None:
        """The fail-closed backstop (T1's opportunistic scanner): a peer that
        completes the TCP handshake and sends nothing is dropped once its
        budget expires. The deadline reads an injected ``_FakeClock``, not
        the wall clock -- the test advances time deterministically instead
        of racing a real ``time.sleep`` against real elapsed time.
        """
        ca = CertificateAuthority.create()
        clock = _FakeClock()
        listener = CrossHostListener(
            _server_context(ca, tmp_path), handshake_budget=0.05, clock=clock
        )
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            stalled = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            stalled.connect(("127.0.0.1", port))  # TCP connects; no TLS bytes ever sent
            try:
                _accept_one(listener)
                assert listener.pending_count == 1

                # The clock hasn't moved: still well before the budget.
                ready = listener.pump_ready()
                assert ready == []
                assert listener.pending_count == 1

                clock.advance(0.1)  # deterministically past the 0.05s budget
                ready = listener.pump_ready()
                assert ready == []
                assert listener.pending_count == 0  # dropped, not left dangling
            finally:
                stalled.close()
        finally:
            listener.shutdown()


class TestPendingCap:
    def test_a_peer_over_the_cap_is_refused_not_queued(self, tmp_path: Path) -> None:
        """Admission control against a handshake-flood burst: once the
        pending set is at ``max_pending``, a newly-accepted peer is refused
        (closed) immediately rather than growing the set further.
        """
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path), max_pending=1)
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            first = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            second = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            first.connect(("127.0.0.1", port))
            second.connect(("127.0.0.1", port))
            try:
                _accept_one(listener)  # admits the first -- fills the cap
                assert listener.pending_count == 1

                _accept_one(listener)  # the second is refused, not queued
                assert listener.pending_count == 1
            finally:
                first.close()
                second.close()
        finally:
            listener.shutdown()

    def test_a_full_pending_set_is_reported_once_however_many_are_refused(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path), max_pending=1)
        peers: list[socket.socket] = []
        try:
            port = _free_port()
            listener.setup("127.0.0.1", port)
            for _ in range(4):
                peers.append(socket.create_connection(("127.0.0.1", port)))
                _accept_one(listener)
        finally:
            for peer in peers:
                peer.close()
            listener.shutdown()

        warnings = [
            r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
        ]
        assert sum("pending-handshake set full" in m for m in warnings) == 1


class TestShutdown:
    def test_shutdown_closes_the_listening_and_pending_sockets(
        self, tmp_path: Path
    ) -> None:
        ca = CertificateAuthority.create()
        listener = CrossHostListener(_server_context(ca, tmp_path))
        port = _free_port()
        listener.setup("127.0.0.1", port)
        stalled = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        stalled.connect(("127.0.0.1", port))
        try:
            _accept_one(listener)
            assert listener.pending_count == 1
        finally:
            stalled.close()

        listener.shutdown()

        assert listener.server_sock is None
        assert listener.pending_count == 0


def _client_hello() -> bytes:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    with pytest.raises(ssl.SSLWantReadError):
        context.wrap_bio(incoming, outgoing).do_handshake()
    return outgoing.read()


@pytest.mark.parametrize("failure", ["reset", "broken-pipe", "garbage", "eof"])
def test_a_failed_server_handshake_leaves_the_other_links_waiting(
    tmp_path: Path, failure: str, caplog: pytest.LogCaptureFixture
) -> None:
    links = TlsLinks(tmp_path)
    healthy, _ = links.pair()
    listener = LoopbackListener.serving(MtlsMaterial(tmp_path).server_context())
    peer = socket.create_connection(("127.0.0.1", listener.port))
    listener.accept_until_pending()

    if failure == "garbage":
        peer.sendall(b"GET / HTTP/1.1\r\n\r\n" * 4)
    elif failure == "eof":
        peer.shutdown(socket.SHUT_WR)
    else:
        peer.sendall(_client_hello())
    if failure == "reset":
        linger = struct.pack("ii", 1, 0)
        peer.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
        peer.close()
    if failure == "broken-pipe":
        (pending,) = listener._listener._pending.values()
        socket.socket.shutdown(pending.sock, socket.SHUT_WR)
    time.sleep(0.05)
    outcome = listener.pump_until_settled()

    assert (outcome.ready, listener.pending_count) == ([], 0)
    assert "handshake with 127.0.0.1 failed" in caplog.text
    with pytest.raises(ssl.SSLWantReadError):
        healthy.recv(1)
    peer.close()
    listener.shutdown()
    links.close()


def test_a_handshake_step_runs_under_the_residue_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    guard = MagicMock()
    guard.__exit__.return_value = None
    monkeypatch.setattr(cross_host_listener, "TLS_CALL", guard, raising=False)
    listener = LoopbackListener.serving(MtlsMaterial(tmp_path).server_context())
    peer = socket.create_connection(("127.0.0.1", listener.port))
    listener.accept_until_pending()
    peer.sendall(b"GET / HTTP/1.1\r\n\r\n")
    time.sleep(0.05)

    listener.pump_until_settled()

    kinds = [c.args[0] for c in guard.__exit__.call_args_list]
    assert any(kind and issubclass(kind, ssl.SSLError) for kind in kinds)
    peer.close()
    listener.shutdown()
