"""Coexistence: one connection thread serves AF_UNIX and cross-host TLS at once.

system.tex "Coexistence with the Local Fast Path": both legs feed the same
connection machinery -- once a TLS peer's handshake (including client-certificate
verification) completes, it converges onto the same admission, read, and decision
path an ``AF_UNIX`` peer uses. This is the one integration test that proves the two
legs share that machinery in the same loop, and that neither regresses the other: a
same-host Hub keeps working as before, unaffected by cross-host being enabled
alongside it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.connection.arrivals import (
    ClientDeparted,
    ClientIdentified,
    SceneArrived,
)
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.wire.model import (
    ConnectMessage,
    PingMessage,
    PongMessage,
    ReadyMessage,
    SceneMessage,
    TextElement,
    recv_message,
    send_message,
)
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay, wait_for

if TYPE_CHECKING:
    from pathlib import Path

_LOCAL_HUB = HubId("local-host.invalid", 1)
_REMOTE_HUB = HubId("hub1.example.com", 2)


def _scene(scene_id: str, content: str) -> SceneMessage:
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id="t", content=content)],
        frame_id=scene_id,
    )


class TestCoexistence:
    def test_af_unix_and_cross_host_clients_are_served_by_one_thread(
        self, tmp_path: Path
    ) -> None:
        material = MtlsMaterial(tmp_path)
        cross_host = LoopbackListener.serving(material.server_context())
        handler = PeerHandler.standard(DisplayLog())
        remote = cross_host.connect(material.trusted_client_context("hub1.example.com"))
        try:
            with ServedDisplay(handler, cross_host=cross_host) as server:
                local = server.dial()
                remote.join()
                tls = remote.socket

                # Both legs are greeted by the one loop.
                assert isinstance(local.receive(), ReadyMessage)
                assert isinstance(
                    recv_message(tls, DISPLAY_VOCABULARY, timeout=3.0), ReadyMessage
                )

                local.send(
                    ConnectMessage(
                        name="local", kind="hub", hub_id=_LOCAL_HUB.wire_token
                    )
                )
                send_message(
                    tls,
                    ConnectMessage(
                        name="remote", kind="hub", hub_id=_REMOTE_HUB.wire_token
                    ),
                    1,
                )
                local.send(_scene("unix-scene", "local"))
                send_message(tls, _scene("tls-scene", "remote"), 2)

                arrivals = wait_for(server, 4)

                assert {
                    a.hub: a.transport
                    for a in arrivals
                    if isinstance(a, ClientIdentified)
                } == {
                    _LOCAL_HUB: "Local",
                    _REMOTE_HUB: "TLS",
                }
                assert {
                    a.scene.id for a in arrivals if isinstance(a, SceneArrived)
                } == {
                    "unix-scene",
                    "tls-scene",
                }
        finally:
            remote.close()

    def test_closing_the_tls_leg_leaves_the_af_unix_leg_untouched(
        self, tmp_path: Path
    ) -> None:
        material = MtlsMaterial(tmp_path)
        cross_host = LoopbackListener.serving(material.server_context())
        handler = PeerHandler.standard(DisplayLog())
        remote = cross_host.connect(material.trusted_client_context("hub1.example.com"))
        try:
            with ServedDisplay(handler, cross_host=cross_host) as server:
                local = server.dial()
                remote.join()
                assert isinstance(local.receive(), ReadyMessage)
                assert isinstance(
                    recv_message(remote.socket, DISPLAY_VOCABULARY, timeout=3.0),
                    ReadyMessage,
                )
                send_message(
                    remote.socket,
                    ConnectMessage(
                        name="remote", kind="hub", hub_id=_REMOTE_HUB.wire_token
                    ),
                    1,
                )
                wait_for(server, 1)

                remote.socket.close()
                departed = wait_for(server, 1)
                local.send(PingMessage(ts=1.0))

                assert [type(a) for a in departed] == [ClientDeparted]
                assert isinstance(local.receive(), PongMessage)
        finally:
            remote.close()
