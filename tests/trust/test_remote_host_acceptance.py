"""One enrollment adds a remote Hub without disconnecting the local Hub."""

from __future__ import annotations

import argparse
import errno
import os
import select
import shlex
import socket
import ssl
import stat
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from typing import IO, Literal

import pytest

from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.hub.cross_host_link import CrossHostEndpoint
from punt_lux.trust.display_tls_settings import DisplayTlsSettings
from punt_lux.wire.model import (
    ConnectMessage,
    PingMessage,
    ReadyMessage,
    recv_message,
    send_message,
)
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from tests.wire.model.display_double import until

_BINARY = Path(__file__).resolve().parents[2] / "packages/lux-trust/dist/lux-trust"
_LOCAL = "127.0.0.1"
_REMOTE = "127.0.0.2"
_LOCAL_HUB = "local-hub.test"
_REMOTE_HUB = "remote-hub.test"
_PRESERVED = ("ca.key", "ca.pem", "display.key", "hub.key", "hub.pem", "loopback.json")


def _shared_port() -> int:
    with socket.socket() as local, socket.socket() as remote:
        try:
            remote.bind((_REMOTE, 0))
        except OSError as exc:
            if exc.errno == errno.EADDRNOTAVAIL:
                pytest.skip("PL-2851 acceptance requires a second loopback address")
            raise
        port = int(remote.getsockname()[1])
        local.bind((_LOCAL, port))
        return port


def _trust(*args: str, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(
        [str(_BINARY), *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, f"lux-trust {args[0]} failed"


def _invitation(stderr: IO[bytes]) -> list[str]:
    output = b""

    def read_invitation() -> bool:
        nonlocal output
        if select.select([stderr], [], [], 0)[0]:
            output += os.read(stderr.fileno(), 4096)
        return any(
            line.startswith(b"  LUX_TRUST_TOKEN=") for line in output.split(b"\n")[:-1]
        )

    assert until(read_invitation, timeout=10), "no enrollment invitation was printed"
    for line in output.splitlines():
        if line.startswith(b"  LUX_TRUST_TOKEN="):
            return shlex.split(line.decode())
    pytest.fail("invitation disappeared")


def _enroll(host_a_dir: Path, host_b_dir: Path, port: int) -> None:
    with subprocess.Popen(
        [
            str(_BINARY),
            "accept",
            "--dir",
            str(host_a_dir),
            "--host",
            _REMOTE,
            "--port",
            str(port),
            "--enroll-port",
            "0",
            "--yes",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    ) as accept:
        try:
            assert accept.stderr is not None
            assignment, _, *join = _invitation(accept.stderr)
            assert join[2::2] == ["--ca-fingerprint", "--ca"]
            name, token = assignment.split("=", 1)
            _trust(
                *join,
                "--dir",
                str(host_b_dir),
                "--host",
                _REMOTE_HUB,
                "--json",
                env={**os.environ, name: token},
            )
            assert accept.wait(timeout=10) == 0
        finally:
            if accept.poll() is None:
                accept.kill()


def _settings(
    monkeypatch: pytest.MonkeyPatch, directory: Path, role: Literal["display", "hub"]
) -> DisplayTlsSettings:
    monkeypatch.setenv("LUX_TRUST_DIR", str(directory))
    parser = argparse.ArgumentParser()
    DisplayTlsSettings.add_arguments(parser)
    settings = DisplayTlsSettings.from_args(parser.parse_args([]), role=role)
    assert settings is not None
    return settings


def _display(
    stack: ExitStack, monkeypatch: pytest.MonkeyPatch, directory: Path
) -> CrossHostListener:
    settings = _settings(monkeypatch, directory, "display")
    listener = CrossHostListener(settings.context(ssl.Purpose.CLIENT_AUTH))
    stack.callback(listener.shutdown)
    listener.setup(settings.bind_address(), settings.port)
    listener.watch_remote(directory)
    listener.log_bound_address()
    return listener


def _connect(
    stack: ExitStack,
    listener: CrossHostListener,
    settings: DisplayTlsSettings,
    hostname: str,
    address: str,
) -> tuple[socket.socket, ssl.SSLSocket]:
    endpoint = CrossHostEndpoint(
        settings.host, settings.port, settings.context(ssl.Purpose.SERVER_AUTH)
    )
    ready: list[ssl.SSLSocket] = []

    def pump() -> bool:
        listener.accept_pending()
        ready.extend(listener.pump_ready())
        return bool(ready)

    with ThreadPoolExecutor(max_workers=1) as worker:
        future = worker.submit(endpoint.scene_dialer(hostname).dial, 5)
        assert until(pump, timeout=5), "no authenticated Hub reached the Display"
        (accepted,) = ready
        peer = stack.enter_context(accepted)
        peer.settimeout(5)
        assert peer.version() == "TLSv1.3"
        assert peer.getsockname() == (address, settings.port)
        certificate = peer.getpeercert()
        assert certificate is not None
        names = certificate.get("subjectAltName")
        assert isinstance(names, tuple) and ("DNS", hostname) in names
        send_message(peer, ReadyMessage())
        result = future.result(timeout=5)
        hub = stack.enter_context(result.sock)
        assert result.ready == ReadyMessage()
        assert result.sent_connect
        message = recv_message(peer, CLIENT_VOCABULARY)
        assert isinstance(message, ConnectMessage)
        assert (message.name, message.kind) == (hostname, "hub")
        return hub, peer


def _assert_trust_stays_local(host_a_dir: Path, host_b_dir: Path) -> None:
    local_files = (*_PRESERVED, "display.pem", "display.json")
    remote_files = ("ca.pem", "hub.pem", "hub.key", "display.json")
    for directory, files in ((host_a_dir, local_files), (host_b_dir, remote_files)):
        for name in files:
            assert stat.S_IMODE((directory / name).stat().st_mode) == 0o600, name
    assert {path.name for path in host_b_dir.glob("*.key")} == {"hub.key"}
    assert not (host_b_dir / "display.pem").exists()
    assert not (host_b_dir / "loopback.json").exists()
    for name in ("hub.key", "hub.pem"):
        if (host_a_dir / name).read_bytes() == (host_b_dir / name).read_bytes():
            pytest.fail(f"the two Hubs have identical {name}")


def test_enroll_remote_hub_live_and_reconnect_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not _BINARY.exists():
        pytest.skip("run make go-build to exercise PL-2851 remote enrollment")
    port = _shared_port()
    for name in os.environ.copy():
        if name.startswith("LUX_DISPLAY_TLS_"):
            monkeypatch.delenv(name)
    host_a_dir, host_b_dir = tmp_path / "host-a", tmp_path / "host-b"
    _trust(
        "local",
        "--dir",
        str(host_a_dir),
        "--host",
        _LOCAL_HUB,
        "--port",
        str(port),
        "--json",
    )
    original = {name: (host_a_dir / name).read_bytes() for name in _PRESERVED}
    assert not (host_a_dir / "display.json").exists()
    assert not host_b_dir.exists()

    with ExitStack() as live:
        listener = _display(live, monkeypatch, host_a_dir)
        primary = listener.server_sock
        assert primary is not None
        settings = _settings(monkeypatch, host_a_dir, "hub")
        local, peer = _connect(live, listener, settings, _LOCAL_HUB, _LOCAL)
        _enroll(host_a_dir, host_b_dir, port)
        _assert_trust_stays_local(host_a_dir, host_b_dir)
        for name, before in original.items():
            if (host_a_dir / name).read_bytes() != before:
                pytest.fail(f"enrollment replaced existing {name}")

        def remote_bound() -> bool:
            listener.accept_pending()
            try:
                with socket.create_connection((_REMOTE, port), timeout=0.2):
                    return True
            except ConnectionRefusedError:
                return False

        assert until(remote_bound, timeout=5)
        settings = _settings(monkeypatch, host_b_dir, "hub")
        assert (settings.host, settings.port) == (_REMOTE, port)
        _connect(live, listener, settings, _REMOTE_HUB, _REMOTE)
        assert listener.server_sock is primary
        ping = PingMessage(ts=1.0)
        send_message(local, ping)
        assert recv_message(peer, CLIENT_VOCABULARY) == ping

    with ExitStack() as restarted:
        listener = _display(restarted, monkeypatch, host_a_dir)
        for directory, hostname, address in (
            (host_a_dir, _LOCAL_HUB, _LOCAL),
            (host_b_dir, _REMOTE_HUB, _REMOTE),
        ):
            settings = _settings(monkeypatch, directory, "hub")
            assert (settings.host, settings.port) == (address, port)
            _connect(restarted, listener, settings, hostname, address)


def test_pairing_leaves_an_unenrolled_display_machine_on_its_local_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not _BINARY.exists():
        pytest.skip("run make go-build to exercise pairing without loopback trust")
    port = _shared_port()
    for name in os.environ.copy():
        if name.startswith("LUX_DISPLAY_TLS_"):
            monkeypatch.delenv(name)
    host_a_dir, host_b_dir = tmp_path / "host-a", tmp_path / "host-b"
    _trust("init", "--dir", str(host_a_dir), "--host", _REMOTE)

    _enroll(host_a_dir, host_b_dir, port)

    assert not (host_a_dir / "loopback.json").exists()
    assert not (host_a_dir / "hub.key").exists()
    monkeypatch.setenv("LUX_TRUST_DIR", str(host_a_dir))
    parser = argparse.ArgumentParser()
    DisplayTlsSettings.add_arguments(parser)
    assert DisplayTlsSettings.from_args(parser.parse_args([]), role="hub") is None

    with ExitStack() as live:
        listener = _display(live, monkeypatch, host_a_dir)
        settings = _settings(monkeypatch, host_b_dir, "hub")
        _connect(live, listener, settings, _REMOTE_HUB, _REMOTE)
