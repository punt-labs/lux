"""The content gate on a promoted cross-host TLS peer, through the real dispatch.

The threat-model suite deliberately stops at the TLS/verification layer and notes
the content gate on a promoted peer as "tested elsewhere." This is elsewhere: a real
mTLS peer is admitted by the connection thread exactly as the cross-host leg does it,
then driven through the genuine ``PeerHandler`` -- no mock of the boundary. It guards
the verify, identify, content order (Invariant 1) and the end-of-stream after a
rejected Connect that drops a pipelined message, against a refactor quietly
regressing either.
"""

from __future__ import annotations

import ssl
import time
from typing import TYPE_CHECKING

from punt_lux.display.connection.arrivals import (
    ClientIdentified,
    SceneArrived,
)
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.wire.model import (
    ConnectMessage,
    ReadyMessage,
    SceneMessage,
    TextElement,
    encode_message,
    recv_message,
    send_message,
)
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.display.connection.arrivals import Arrival


def _scene() -> SceneMessage:
    return SceneMessage(
        id="s", elements=[TextElement(id="t", content="x")], frame_id="s"
    )


def _is_closed_by_display(sock: ssl.SSLSocket, timeout: float = 5.0) -> bool:
    """Read until the display ends the stream; ``False`` if it never does."""
    sock.settimeout(timeout)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if not sock.recv(65536):
                return True
        except TimeoutError:
            return False
        except OSError:
            return True
    return False


def _everything_arrived(server: ServedDisplay[PeerHandler]) -> list[Arrival]:
    return list(server.thread.inbox.drain())


class TestPromotedContentGate:
    def test_a_scene_before_identify_is_rejected_and_closed(
        self, tmp_path: Path
    ) -> None:
        material = MtlsMaterial(tmp_path)
        cross_host = LoopbackListener.serving(material.server_context())
        client = cross_host.connect(material.trusted_client_context("hub1.example.com"))
        try:
            with ServedDisplay(
                PeerHandler.standard(DisplayLog()), cross_host=cross_host
            ) as server:
                client.join()
                assert isinstance(
                    recv_message(client.socket, DISPLAY_VOCABULARY, timeout=3.0),
                    ReadyMessage,
                )
                # No ConnectMessage first -- an unidentified connection.
                send_message(client.socket, _scene(), 1)

                assert _is_closed_by_display(client.socket)  # closed
                arrivals = _everything_arrived(server)
                assert not any(isinstance(a, SceneArrived) for a in arrivals)
                assert not any(isinstance(a, ClientIdentified) for a in arrivals)
        finally:
            client.close()

    def test_a_bad_san_connect_then_scene_is_rejected_and_the_scene_dropped(
        self, tmp_path: Path
    ) -> None:
        material = MtlsMaterial(tmp_path)
        cross_host = LoopbackListener.serving(material.server_context())
        client = cross_host.connect(material.trusted_client_context("hub1.example.com"))
        try:
            with ServedDisplay(
                PeerHandler.standard(DisplayLog()), cross_host=cross_host
            ) as server:
                client.join()
                assert isinstance(
                    recv_message(client.socket, DISPLAY_VOCABULARY, timeout=3.0),
                    ReadyMessage,
                )
                # Pipelined in one write: a Gate-2-failing connect (the declared
                # hostname does not match the peer cert SAN hub1.example.com)
                # followed by a scene. The connect ends the connection; the scene
                # must be dropped, not processed against the closed connection.
                bad_hub = HubId("attacker.example.com", 123)
                connect = ConnectMessage(
                    name="lux-mcp", kind="hub", hub_id=bad_hub.wire_token
                )
                client.socket.sendall(
                    encode_message(connect, 1) + encode_message(_scene(), 2)
                )

                assert _is_closed_by_display(client.socket)  # closed at Gate 2
                arrivals = _everything_arrived(server)
                assert not any(isinstance(a, ClientIdentified) for a in arrivals)
                assert not any(isinstance(a, SceneArrived) for a in arrivals)
                assert server.handler.generation_for_hub(bad_hub.wire_token) is None
        finally:
            client.close()
