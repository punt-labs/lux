"""A wide columns group from an older Hub never costs the Display its connection.

The 32-column cap is a submission rule (DES-039 ``validate()``), not a decode
rule: the Display decodes every scene a Hub resends, and a decode error drops
the whole Hub connection, so unrelated scenes stop too.
"""

from __future__ import annotations

from punt_lux.display.connection.arrivals import SceneArrived
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.wire.model import ConnectMessage, ReadyMessage, encode_frame
from punt_lux.wire.model.identity import HubId
from tests.display.connection.connection_harness import ServedDisplay, wait_for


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
            "seq": 2,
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
            "seq": 3,
            "elements": [text],
        }
    )


def test_a_wide_group_and_the_next_scene_both_arrive_on_one_connection() -> None:
    log = DisplayLog()
    errors: list[tuple[str, str, str]] = []
    handler = PeerHandler.standard(log)
    with ServedDisplay(
        handler, record_error=lambda sev, msg, ctx: errors.append((sev, msg, ctx))
    ) as server:
        peer = server.dial()
        assert isinstance(peer.receive(), ReadyMessage)
        peer.send(
            ConnectMessage(name="hub", kind="hub", hub_id=HubId.stub().wire_token)
        )
        peer.socket.sendall(_wide_scene_frame(33))
        peer.socket.sendall(_plain_scene_frame())

        arrivals = wait_for(server, 3)

        scenes = [a.scene.id for a in arrivals if isinstance(a, SceneArrived)]
        assert errors == []
        assert scenes == ["wide-scene", "plain-scene"]
        assert not peer.is_closed_by_display(0.3)
