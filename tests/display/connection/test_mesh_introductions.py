"""Authenticated Display introductions on the production connection loop."""

from __future__ import annotations

import socket
from contextlib import ExitStack
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model import (
    AcceptedMessage,
    ConnectMessage,
    ReadyMessage,
    RejectedMessage,
    recv_message,
    send_message,
)
from punt_lux.wire.model.framing import encode_frame
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.messages.connect_message import (
    MeshDeclaration,
    MeshRefused,
    MeshRosterMessage,
)
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay

if TYPE_CHECKING:
    from pathlib import Path


def _read(sock: socket.socket) -> object:
    return recv_message(sock, DISPLAY_VOCABULARY, timeout=3.0)


@pytest.mark.integration
def test_invalid_store_never_enters_display_roster(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": "workspace"})
    material = MtlsMaterial(tmp_path)
    listener = LoopbackListener.serving(material.server_context())
    with ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener):
        context = material.trusted_client_context("actual.example")
        context.check_hostname = True
        raw = socket.create_connection(("127.0.0.1", listener.port), timeout=4)
        with context.wrap_socket(raw, server_hostname="display.example.com") as sock:
            assert isinstance(_read(sock), ReadyMessage)
            identity = HubId("actual.example", 42).wire_token
            frame = ConnectMessage(
                "hub", "hub", identity, hub_instance_id="invalid"
            ).to_dict()
            frame["seq"] = 1
            frame["mesh"] = {
                "version": 1,
                "action": "join",
                "layout_id": "workspace",
                "generation": 1,
                "peer": {
                    "instance_id": "invalid",
                    "hostname": "actual.example",
                    "host": "127.0.0.1",
                    "port": 8000,
                },
            }
            sock.sendall(encode_frame(frame))
            assert isinstance(_read(sock), RejectedMessage)
    assert not list(RoomsFile.at_home().path.parent.glob("roster-*.json"))


def _declare(sock: socket.socket, peer: MeshPeer, seq: int = 1) -> None:
    declaration = MeshDeclaration(
        "join" if seq == 1 else "withdraw", peer, "workspace", seq
    )
    send_message(
        sock,
        ConnectMessage(
            "hub",
            "hub",
            HubId(peer.hostname, 42).wire_token,
            hub_instance_id=peer.instance_id,
            mesh=declaration,
        ),
        seq,
    )
    assert _read(sock) == AcceptedMessage(seq=seq)


@pytest.mark.integration
def test_second_live_process_cannot_claim_same_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": "workspace"})
    material = MtlsMaterial(tmp_path)
    listener = LoopbackListener.serving(material.server_context())
    peer = MeshPeer("a" * 32, "shared.example", "127.0.0.1", 8444)
    with (
        ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener),
        ExitStack() as clients,
    ):
        context = material.trusted_client_context(peer.hostname)
        context.check_hostname = True
        for pid in (42, 43):
            raw = socket.create_connection(("127.0.0.1", listener.port), timeout=4)
            sock = clients.enter_context(
                context.wrap_socket(raw, server_hostname="display.example.com")
            )
            assert isinstance(_read(sock), ReadyMessage)
            send_message(
                sock,
                ConnectMessage(
                    "hub",
                    "hub",
                    HubId(peer.hostname, pid).wire_token,
                    hub_instance_id=peer.instance_id,
                    mesh=MeshDeclaration("join", peer, "workspace", 1),
                ),
                1,
            )
            assert _read(sock) == AcceptedMessage(seq=1)
            if pid == 42:
                assert isinstance(_read(sock), MeshRosterMessage)
            else:
                assert _read(sock) == MeshRefused("registration")


@pytest.mark.integration
def test_three_tls_hubs_absence_restart_and_withdrawal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": "workspace"})
    material = MtlsMaterial(tmp_path)
    peers = tuple(
        MeshPeer(f"{i:032x}", f"h{i}.example", f"10.0.0.{i}", 8444) for i in range(1, 4)
    )
    for restart in (False, True):
        listener = LoopbackListener.serving(material.server_context())
        with (
            ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener),
            ExitStack() as stack,
        ):
            live: list[socket.socket] = []
            for i, peer in enumerate(peers):
                context = material.trusted_client_context(peer.hostname)
                context.check_hostname = True
                raw = socket.create_connection(("127.0.0.1", listener.port), timeout=4)
                client = stack.enter_context(
                    context.wrap_socket(raw, server_hostname="display.example.com")
                )
                assert isinstance(_read(client), ReadyMessage)
                _declare(client, peer)
                live.append(client)
                expected = (
                    MeshRoster("workspace", 3, peers)
                    if restart
                    else MeshRoster("workspace", i + 1, peers[: i + 1])
                )
                for sock in [client] if restart else live:
                    assert _read(sock) == MeshRosterMessage(expected)
            if restart:
                live[0].close()
                _declare(live[2], peers[2], 2)
                assert _read(live[1]) == MeshRosterMessage(
                    MeshRoster("workspace", 4, peers[:2])
                )
                send_message(
                    live[2],
                    ConnectMessage(
                        "hub",
                        "hub",
                        HubId(peers[2].hostname, 42).wire_token,
                        hub_instance_id=peers[2].instance_id,
                        mesh=MeshDeclaration("join", peers[2], "workspace", 1),
                    ),
                    3,
                )
                assert _read(live[2]) == AcceptedMessage(seq=3)
                assert _read(live[2]) == MeshRefused("registration")


@pytest.mark.integration
def test_wrong_host_cannot_register(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": "workspace"})
    material = MtlsMaterial(tmp_path)
    listener = LoopbackListener.serving(material.server_context())
    with ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener):
        context = material.trusted_client_context("actual.example")
        context.check_hostname = True
        raw = socket.create_connection(("127.0.0.1", listener.port), timeout=4)
        with context.wrap_socket(raw, server_hostname="display.example.com") as sock:
            assert isinstance(_read(sock), ReadyMessage)
            peer = MeshPeer("a" * 32, "impostor.example", "10.0.0.4", 8444)
            send_message(
                sock,
                ConnectMessage(
                    "hub",
                    "hub",
                    HubId("actual.example", 42).wire_token,
                    hub_instance_id=peer.instance_id,
                    mesh=MeshDeclaration("join", peer, "workspace", 1),
                ),
                1,
            )
            assert _read(sock) == AcceptedMessage(seq=1)
            assert _read(sock) == MeshRefused("identity")
    assert not list(RoomsFile.at_home().path.parent.glob("roster-*.json"))
