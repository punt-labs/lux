"""A first install provisions both peers for an authenticated loopback link."""

from __future__ import annotations

import argparse
import json
import os
import socket
import ssl
import stat
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.hub.cross_host_link import CrossHostEndpoint
from punt_lux.trust.display_tls_settings import DisplayTlsSettings
from punt_lux.wire.model import ConnectMessage, ReadyMessage, recv_message, send_message
from punt_lux.wire.model.machine_name import MachineName
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from tests.wire.model.display_double import until

_BINARY = Path(__file__).resolve().parents[2] / "packages/lux-trust/dist/lux-trust"
_LOOPBACK = "127.0.0.1"
_PEERS = ("ca", "display", "hub")
_NAME = "loopback-acceptance"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((_LOOPBACK, 0))
        return int(probe.getsockname()[1])


def _provision(directory: Path, host: str, port: int) -> object:
    result = subprocess.run(
        [
            str(_BINARY),
            "local",
            "--dir",
            str(directory),
            "--host",
            host,
            "--port",
            str(port),
            "--json",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _receive_connect(listener: CrossHostListener, host: str) -> ConnectMessage:
    ready: list[ssl.SSLSocket] = []

    def pump() -> bool:
        listener.accept_pending()
        ready.extend(listener.pump_ready())
        return bool(ready)

    assert until(pump, timeout=10), "no authenticated Hub reached the listener"
    (peer,) = ready
    with peer:
        peer.settimeout(5)
        assert peer.version() == "TLSv1.3"
        certificate = peer.getpeercert()
        assert certificate is not None
        names = certificate.get("subjectAltName")
        assert isinstance(names, tuple) and ("DNS", host) in names
        send_message(peer, ReadyMessage())
        message = recv_message(peer, CLIENT_VOCABULARY)
        assert isinstance(message, ConnectMessage)
        return message


def test_first_install_connects_over_loopback_mtls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not _BINARY.exists():
        pytest.skip("run make go-build to exercise Go-to-Python loopback acceptance")

    host, port = MachineName.resolve(), _free_port()
    fresh = _provision(tmp_path, host, port)
    assert isinstance(fresh, dict) and fresh["created"] is True
    for name in [f"{peer}.{suffix}" for peer in _PEERS for suffix in ("key", "pem")] + [
        "loopback.json"
    ]:
        file = tmp_path / name
        assert file.is_file()
        assert stat.S_IMODE(file.stat().st_mode) == 0o600, name
    assert json.loads((tmp_path / "loopback.json").read_text()) == {
        "host": _LOOPBACK,
        "port": port,
    }
    keys = {tmp_path / f"{peer}.key" for peer in _PEERS}
    original = {key: key.read_bytes() for key in keys}
    reused = _provision(tmp_path, host, port)
    assert isinstance(reused, dict) and reused["created"] is False
    for key in keys:
        unchanged = key.read_bytes() == original[key]
        assert unchanged, f"{key.name} changed on reuse"

    monkeypatch.setenv("LUX_TRUST_DIR", str(tmp_path))
    for var in os.environ.copy():
        if var.startswith("LUX_DISPLAY_TLS_"):
            monkeypatch.delenv(var)
    parser = argparse.ArgumentParser()
    DisplayTlsSettings.add_arguments(parser)
    args = parser.parse_args([])
    display = DisplayTlsSettings.from_args(args, role="display")
    hub = DisplayTlsSettings.from_args(args, role="hub")
    assert display is not None and hub is not None
    assert display.bind_address() == _LOOPBACK

    listener = CrossHostListener(display.context(ssl.Purpose.CLIENT_AUTH))
    listener.setup(display.bind_address(), display.port)
    try:
        assert listener.server_sock is not None
        assert listener.server_sock.getsockname() == (_LOOPBACK, port)
        endpoint = CrossHostEndpoint(
            hub.host, hub.port, hub.context(ssl.Purpose.SERVER_AUTH)
        )
        with ThreadPoolExecutor(max_workers=1) as display_thread:
            connect = display_thread.submit(_receive_connect, listener, host)
            result = endpoint.scene_dialer(_NAME).dial(5)
            with result.sock:
                assert result.ready == ReadyMessage()
                assert result.sent_connect
                message = connect.result(timeout=5)
                assert message.name == _NAME
                assert message.kind == "hub"
    finally:
        listener.shutdown()
