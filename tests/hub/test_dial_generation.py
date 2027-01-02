"""A pinned dial's name is process-scoped, deterministic, and not a capability."""

from __future__ import annotations

import socket
import ssl
from itertools import count
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.hub.dial_generation import DialGeneration
from punt_lux.hub.dial_socket import DialSocket
from punt_lux.hub.display_requests import DisplayRequests
from punt_lux.hub.handshake_outcome import HandshakeResult
from punt_lux.wire.model import ReadyMessage
from tests.kernel.test_tls_residue import TlsLinks

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.hub.reply_sink import ReplySink


def test_pinned_ports_keep_one_name_and_new_dials_get_new_serials() -> None:
    with patch("punt_lux.hub.dial_generation.DialSocket"):
        first = DialGeneration(MagicMock(), MagicMock())
        second = DialGeneration(MagicMock(), MagicMock())
    first_port = DisplayRequests(first, MagicMock())
    assert first_port.connection_id == DisplayRequests(first, MagicMock()).connection_id
    assert (
        first_port.connection_id != DisplayRequests(second, MagicMock()).connection_id
    )
    assert int(second.connection_id.split(":")[-1]) > int(
        first.connection_id.split(":")[-1]
    )


def test_distinct_hub_processes_and_start_times_cannot_reuse_a_dial_name() -> None:
    names = []
    for pid, started in [(100, 10), (101, 10), (100, 11)]:
        with (
            patch("punt_lux.hub.dial_generation.DialSocket"),
            patch("punt_lux.hub.dial_identity.os.getpid", return_value=pid),
            patch("punt_lux.hub.dial_identity._HUB_STARTED", started),
            patch("punt_lux.hub.dial_identity._DIAL_SEQUENCE", count(1)),
        ):
            names.append(DialGeneration(MagicMock(), MagicMock()).connection_id)
    assert names == ["100:10:1", "101:10:1", "100:11:1"]


def test_a_read_that_fails_leaves_the_next_scene_link_open(tmp_path: Path) -> None:
    links = TlsLinks(tmp_path)
    try:
        broken_sock, broken_peer = links.pair()
        healthy_sock, healthy_peer = links.pair()
        broken = _dial_socket(broken_sock)
        healthy = _dial_socket(healthy_sock)
        # Our side can no longer write, so reading the end of the stream fails.
        socket.socket.shutdown(broken_sock, socket.SHUT_RDWR)

        with pytest.raises(BrokenPipeError):
            broken.poll(1.0)

        healthy_peer.sendall(b"z")
        assert healthy.poll(1.0) == b"z"
        broken_peer.close()
        healthy_sock.settimeout(0.0)
        with pytest.raises(ssl.SSLWantReadError):
            healthy_sock.recv(1)
    finally:
        links.close()


def _dial_socket(sock: ssl.SSLSocket) -> DialSocket:
    sock.settimeout(None)
    dial = HandshakeResult(sock, "display", ReadyMessage())
    return DialSocket(dial, cast("ReplySink", object()), require_open=lambda: None)
