"""The negotiated Display connection is the sole roster source."""

from __future__ import annotations

import socket
import ssl
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.hub.dial_generation import DialEnds, DialGeneration
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.handshake_outcome import DisplayNotConnectedError
from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.inbound_router import InboundRouter
from punt_lux.hub.interaction_handlers import InteractionHandlers
from punt_lux.hub.mesh.roster_cache import RosterCache
from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.hub.mesh.roster_handoff import RosterHandoff
from punt_lux.hub.mesh.roster_intent import RosterIntent
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model import (
    AcceptedMessage,
    ConnectMessage,
    ReadyMessage,
    recv_message,
    send_message,
)
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.messages.connect_message import (
    MeshDeclaration,
    MeshRosterMessage,
)
from punt_lux.wire.model.messages.wire_vocabulary import (
    CLIENT_VOCABULARY,
    DISPLAY_VOCABULARY,
)
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.pty.restart_rig import wait_until

if TYPE_CHECKING:
    from pathlib import Path


def test_corrupt_store_keeps_ordinary_handshake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    directory = HubPaths().dir
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "hub-instance-id").write_text("invalid", encoding="ascii")
    client, display = socket.socketpair()
    with client, display:
        send_message(display, ReadyMessage())
        result = HandshakeConnector(name="lux", kind="hub").complete_handshake(
            client, "test", 1
        )
        connect = recv_message(display, CLIENT_VOCABULARY, timeout=1)
        assert isinstance(connect, ConnectMessage)
        assert connect.hub_instance_id == "" and connect.mesh is None
        assert result.sent_connect and result.mesh is None


def test_identity_failure_closes_dial(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(_instance: HubInstance) -> str:
        raise OSError("unavailable")

    monkeypatch.setattr(HubInstance, "instance_id", unavailable)
    client, display = socket.socketpair()
    with client, display:
        send_message(display, ReadyMessage())
        with pytest.raises(DisplayNotConnectedError):
            HandshakeConnector(name="lux", kind="hub").complete_handshake(
                client, "test", 1
            )
        assert client.fileno() == -1


def test_recover_withdrawal_from_alternate_copy(tmp_path: Path) -> None:
    peer = MeshPeer(HubInstance(tmp_path).instance_id(), "h.example", "127.0.0.1", 9000)
    handoff = RosterHandoff(tmp_path, "authority")
    withdrawal = MeshDeclaration("withdraw", peer, "layout", 2)
    handoff.configure(withdrawal)
    next(tmp_path.glob("withdraw-*.json")).write_text("{", encoding="utf-8")
    assert handoff.declaration(peer.instance_id, "h.example") == withdrawal


@pytest.mark.parametrize("failed", [1, 2])
def test_either_withdraw_write_vetoes_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failed: int
) -> None:
    peer = MeshPeer(HubInstance(tmp_path).instance_id(), "h.example", "127.0.0.1", 9000)
    handoff = RosterHandoff(tmp_path, "authority")
    handoff.configure(MeshDeclaration("join", peer, "layout", 1))
    original = RosterFile.replace
    calls = []

    def save(file: RosterFile, value: object) -> None:
        calls.append(file)
        if len(calls) == failed:
            raise OSError("disk error")
        original(file, value)

    monkeypatch.setattr(RosterFile, "replace", save)

    def no_retry(_timer: object) -> None:
        pass

    monkeypatch.setattr("punt_lux.hub.mesh.roster_intent.Timer.start", no_retry)
    monkeypatch.setattr(RosterIntent, "_pending", {})
    withdrawal = MeshDeclaration("withdraw", peer, "layout", 2)
    handoff.configure(withdrawal)
    assert len(calls) == 2
    monkeypatch.setattr(RosterIntent, "_pending", {})
    assert (
        RosterHandoff(tmp_path, "authority").declaration(peer.instance_id, "h.example")
        == withdrawal
    )


def test_invalid_local_intent_can_be_disabled(tmp_path: Path) -> None:
    peer = MeshPeer(HubInstance(tmp_path).instance_id(), "h.example", "127.0.0.1", 9000)
    handoff = RosterHandoff(tmp_path, "authority")
    handoff.configure(MeshDeclaration("join", peer, "layout", 1))
    next(tmp_path.glob("consent-*.json")).write_text("{", encoding="utf-8")
    assert handoff.current("layout") is None
    withdrawal = MeshDeclaration("withdraw", peer, "layout", 2)
    handoff.configure(withdrawal)
    assert handoff.declaration(peer.instance_id, "h.example") == withdrawal


def test_choice_requires_newer_consent_and_same_authority(tmp_path: Path) -> None:
    peer = MeshPeer(HubInstance(tmp_path).instance_id(), "h.example", "127.0.0.1", 9000)
    same = RosterHandoff(tmp_path, "authority")
    join = MeshDeclaration("join", peer, "layout", 1)
    same.configure(join)
    assert (
        RosterHandoff(tmp_path, "authority").declaration(peer.instance_id, "h.example")
        == join
    )
    assert (
        RosterHandoff(tmp_path, "different").declaration(peer.instance_id, "h.example")
        is None
    )
    assert same.declaration("other", "h.example") is None
    assert same.declaration(peer.instance_id, "other.example") is None
    same.configure(MeshDeclaration("withdraw", peer, "layout", 2))
    with pytest.raises(ValueError):
        same.configure(join)
    again = MeshDeclaration("join", peer, "layout", 3)
    same.configure(again)
    assert same.declaration(peer.instance_id, "h.example") == again


def test_authority_requires_verified_display(tmp_path: Path) -> None:
    context = MtlsMaterial(tmp_path).trusted_client_context("one.example")
    assert context.verify_mode == ssl.CERT_REQUIRED
    with pytest.raises(ValueError):
        RosterHandoff.authority(context, "display.example.com")
    context.check_hostname = True
    authority = RosterHandoff.authority(context, "display.example.com")
    assert authority != RosterHandoff.authority(context, "another.example.com")
    other = MtlsMaterial(tmp_path).trusted_client_context("one.example")
    other.check_hostname = True
    assert authority != RosterHandoff.authority(other, "display.example.com")


@pytest.mark.integration
def test_handoff_and_offline_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": "layout"})
    material = MtlsMaterial(tmp_path)
    listener = LoopbackListener.serving(material.server_context())
    directory = HubPaths().dir
    name = HubId.current().hostname
    peer = MeshPeer(HubInstance(directory).instance_id(), name, "127.0.0.1", 9000)
    context = material.trusted_client_context(name)
    context.check_hostname = True
    authority = RosterHandoff.authority(context, "display.example.com")
    cache = RosterCache(directory, authority)
    roster = MeshRoster("layout", 1, (peer,))
    with ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener):
        raw = socket.create_connection(("127.0.0.1", listener.port), timeout=4)
        with context.wrap_socket(raw, server_hostname="display.example.com") as sock:
            intent = RosterHandoff(directory, authority)
            assert intent.declaration(peer.instance_id, name) is None
            intent.configure(MeshDeclaration("join", peer, "layout", 1))
            handshake = HandshakeConnector(name="lux", kind="hub").complete_handshake(
                sock, "display", 3
            )
            generation = DialGeneration(
                handshake,
                DialEnds(
                    retire=lambda _dial, _why: True, by_writer=lambda _dial, _why: True
                ),
            )
            assert isinstance(
                recv_message(sock, DISPLAY_VOCABULARY, timeout=3), AcceptedMessage
            )
            message = recv_message(sock, DISPLAY_VOCABULARY, timeout=3)
            assert isinstance(
                message, MeshRosterMessage
            ) and message == MeshRosterMessage(roster)
            router = InboundRouter(InteractionHandlers())
            router.route(generation, message, inline=True)
            router.route(generation, MeshRosterMessage(MeshRoster("other", 2, (peer,))))
            assert wait_until(lambda: intent.current("layout") == roster, 5)
            generation.shut()
    assert cache.load("layout") == roster
    assert cache.load("other") is None
    (directory / "hub-instance-id").write_text("not-a-store", encoding="ascii")
    assert intent.current("layout") is None
    (directory / "hub-instance-id").write_text(peer.instance_id, encoding="ascii")
    intent.configure(MeshDeclaration("withdraw", peer, "layout", 2))
    assert intent.current("layout") is None
    assert intent.declaration(peer.instance_id, name) == MeshDeclaration(
        "withdraw", peer, "layout", 2
    )
