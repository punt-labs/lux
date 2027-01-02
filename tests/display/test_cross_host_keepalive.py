"""The Display watches each accepted Hub connection for a peer that vanishes."""

from __future__ import annotations

import logging
import socket
from typing import TYPE_CHECKING

import pytest

from punt_lux.trust.tcp_liveness import TcpLiveness
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture
def material(tmp_path: Path) -> MtlsMaterial:
    return MtlsMaterial(tmp_path)


@pytest.fixture
def display(material: MtlsMaterial) -> Iterator[LoopbackListener]:
    listener = LoopbackListener.serving(material.server_context())
    try:
        yield listener
    finally:
        listener.shutdown()


def test_an_accepted_socket_carries_the_liveness_options(
    display: LoopbackListener, material: MtlsMaterial
) -> None:
    client = display.connect(material.trusted_client_context("hub.example.com"))
    try:
        (accepted,) = display.pump_until_settled().ready
        with accepted:
            liveness = TcpLiveness()
            assert accepted.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) != 0
            assert [
                (name, accepted.getsockopt(socket.IPPROTO_TCP, name))
                for name, _value in liveness.options
            ] == list(liveness.options)
    finally:
        client.join()
        client.close()


def test_a_socket_refusing_the_options_is_dropped_and_accepting_goes_on(
    display: LoopbackListener,
    material: MtlsMaterial,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def refuse(_self: TcpLiveness, _sock: socket.socket) -> None:
        raise OSError("option refused")

    context = material.trusted_client_context("hub.example.com")
    with monkeypatch.context() as patch, caplog.at_level(logging.WARNING):
        patch.setattr(TcpLiveness, "apply", refuse)
        refused = display.connect(context)
        outcome = display.pump_until_settled(rounds=100)
        refused.join()
    assert outcome.ready == []
    assert display.pending_count == 0
    assert refused.handshake_failed()
    assert "option refused" in caplog.text

    client = display.connect(context)
    try:
        (accepted,) = display.pump_until_settled().ready
        accepted.close()
    finally:
        client.join()
        client.close()
