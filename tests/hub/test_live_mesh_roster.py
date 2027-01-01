"""Introduce three independent Hub processes through the Display connection loop."""

from __future__ import annotations

import ssl
from contextlib import ExitStack
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.roster_handoff import RosterHandoff
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model.messages.connect_message import MeshDeclaration
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.pty.restart_rig import HubProcess, Sandbox, wait_until

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.integration
def test_three_hub_processes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": "layout"})
    material = MtlsMaterial(tmp_path)
    ca = material.ca
    anchor = tmp_path / "ca.pem"
    anchor.write_bytes(ca.certificate_pem())
    server = ca.trust_anchor().build_ssl_context()
    server.load_cert_chain(*material.write_pair(*ca.issue_leaf("localhost")))
    listener = LoopbackListener.serving(server)
    context = ca.trust_anchor().build_ssl_context(ssl.Purpose.SERVER_AUTH)
    authority = RosterHandoff.authority(context, "localhost")
    nodes: list[MeshPeer] = []
    copies: list[RosterHandoff] = []
    with ExitStack() as stack:
        with ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener):
            for index in range(3):
                sandbox = Sandbox()
                stack.callback(sandbox.remove)
                directory = sandbox.home / ".punt-labs" / "lux"
                ident = HubInstance(directory).instance_id()
                hostname = "local.example" if index < 2 else "other.example"
                peer = MeshPeer(ident, hostname, "127.0.0.1", 10000 + index)
                (sandbox.home / "sitecustomize.py").write_text(
                    "import socket\n"
                    f"socket.getfqdn = lambda name='': name or {hostname!r}\n",
                    encoding="utf-8",
                )
                nodes.append(peer)
                cert, key = material.write_pair(*ca.issue_leaf(peer.hostname))
                copy = RosterHandoff(directory, authority)
                copy.configure(MeshDeclaration("join", peer, "layout", 1))
                copies.append(copy)
                process = HubProcess(
                    sandbox,
                    {
                        "PYTHONPATH": str(sandbox.home),
                        "LUX_DISPLAY_TLS_HOST": "localhost",
                        "LUX_DISPLAY_TLS_PORT": str(listener.port),
                        "LUX_DISPLAY_TLS_CA": str(anchor),
                        "LUX_DISPLAY_TLS_CERT": str(cert),
                        "LUX_DISPLAY_TLS_KEY": str(key),
                        "XDG_RUNTIME_DIR": str(sandbox.home),
                        "DISPLAY": ":197",
                    },
                )
                stack.callback(process.stop)
                process.wait_listening()
                expected = MeshRoster("layout", index + 1, tuple(nodes))

                def received(snapshot: MeshRoster = expected) -> bool:
                    return all(c.current("layout") == snapshot for c in copies)

                assert wait_until(received, 12)
        assert all(
            c.current("layout") == MeshRoster("layout", 3, tuple(nodes)) for c in copies
        )
