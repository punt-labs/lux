"""A wide columns group from an older Hub never costs the Display its connection.

The 32-column cap is a submission rule (DES-039 ``validate()``), not a decode
rule: the Display decodes every scene a Hub resends, and a decode error drops
the whole Hub connection, so unrelated scenes stop too.
"""

from __future__ import annotations

import socket
import tempfile
from pathlib import Path

from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
from punt_lux.display.socket_server import SocketListener
from punt_lux.wire.model import ReadyMessage, encode_frame, recv_message
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY


def _wide_scene_frame(count: int) -> bytes:
    """Frame a scene whose one columns group holds ``count`` text children."""
    group = {
        "kind": "group",
        "id": "wide",
        "layout": "columns",
        "children": [
            {"kind": "text", "id": f"t{n}", "content": "x"} for n in range(count)
        ],
    }
    return encode_frame(
        {
            "type": "scene",
            "id": "wide-scene",
            "frame_id": "f",
            "seq": 1,
            "elements": [group],
        }
    )


def _plain_scene_frame() -> bytes:
    text = {"kind": "text", "id": "t", "content": "hello"}
    return encode_frame(
        {
            "type": "scene",
            "id": "plain-scene",
            "frame_id": "f",
            "seq": 2,
            "elements": [text],
        }
    )


def test_a_wide_group_and_the_next_scene_both_arrive_on_one_connection() -> None:
    received: list[str] = []
    errors: list[tuple[str, str, str]] = []
    server = SocketListener(
        SocketListenerCallbacks(
            on_message=lambda _sock, msg: received.append(getattr(msg, "id", "")),
            on_client_disconnected=lambda _fd: None,
            on_error=lambda sev, msg, ctx: errors.append((sev, msg, ctx)),
        )
    )
    sock_path = Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock"
    try:
        server.setup(sock_path)
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(sock_path))
        try:
            server.accept_connections()
            ready = recv_message(client, DISPLAY_VOCABULARY, timeout=2.0)
            assert isinstance(ready, ReadyMessage)
            client.sendall(_wide_scene_frame(33))
            client.sendall(_plain_scene_frame())
            server.poll_clients()
            assert errors == []
            assert received == ["wide-scene", "plain-scene"]
            assert len(server.clients) == 1
        finally:
            client.close()
    finally:
        server.shutdown()
