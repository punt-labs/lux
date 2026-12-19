"""The handshake lists the frames the Hub kept for an owner, in the owner's names."""

from __future__ import annotations

from punt_lux.wire.model.messages.listen import ReadyFrame
from tests.hub.test_owed_end_notices import _away
from tests.hub.test_ws_listen import _HEADERS, _wired


def test_ready_lists_the_frames_the_hub_kept_for_the_returning_owner() -> None:
    wiring = _wired()
    [shown] = _away(wiring, ("s1", "board"))

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ready = ReadyFrame.model_validate(ws.receive_json())

    [kept] = ready.kept_frames
    assert (kept.frame_id, kept.generation, kept.scene_ids) == (
        "board",
        shown,
        ("s1",),
    )


def test_ready_of_an_owner_holding_nothing_lists_no_frames() -> None:
    wiring = _wired()

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ready = ReadyFrame.model_validate(ws.receive_json())

    assert ready.kept_frames == ()


def test_a_ready_from_an_older_hub_without_kept_frames_still_parses() -> None:
    ready = ReadyFrame.model_validate_json('{"kind": "ready", "connection_id": "c"}')

    assert ready.kept_frames == ()
