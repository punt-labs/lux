"""Drive a guarded Hub over loopback, without a Display or publisher seat."""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING

import httpx
import pytest

from punt_lux.hub import hub_clients, hub_display, hub_lifecycle
from punt_lux.hub.frame_end_outcome import FrameEnded
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.room_writer import RoomWriter
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.local_host import LocalHost
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from tests.hub.test_mcp_transport import _running_luxd
from tests.hub.test_room_snapshot import Resident
from tests.placed_terminal import ORIGIN, ROOM, placed_terminal
from tests.rest._fakes import ForbiddenPort, make_facade

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture
def private_readers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("HOME", str(tmp_path))
    before = set(hub_clients.sessions())
    hub_display.rooms.connected("")
    try:
        yield
    finally:
        for owner in set(hub_clients.sessions()) - before:
            hub_lifecycle.depart(owner)
        hub_display.rooms.connected("")


@pytest.mark.integration
@pytest.mark.usefixtures("private_readers")
def test_live_readers_and_passive_report() -> None:
    alice = (
        ClientHeaders.to_wire(ClientIdentity(kind="cli", name="Alice", host="reader"))
        | ORIGIN.to_headers()
    )
    bob = alice | {"X-Lux-Client-Name": "Bob"}
    claimed = ClientIdentity(kind="cli", name="forged", host="forged")
    cron = ClientHeaders.to_wire(claimed)
    expected = RoomWriter.identify(Scope.in_process(ConnectionId("publisher")))
    assert expected
    with (
        _running_luxd() as port,
        placed_terminal(),
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=10
        ) as client,
    ):
        assert not client.get("/frames").is_success
        for name, headers in (("alice-panel", alice), ("bob-panel", bob)):
            body = {
                "scene_id": name,
                "elements": [
                    {
                        "id": "tests",
                        "kind": "table",
                        "columns": ["Test"],
                        "rows": [["test_save"]],
                    }
                ],
            }
            response = client.put("/scenes/" + name, headers=headers, json=body)
            assert response.is_success, response.text
            [key] = [sid for sid in hub_display.live_scene_ids() if sid.endswith(name)]
            assert hub_display.rooms.frame_room(key) == ROOM
            assert hub_display.rooms.receive(
                key,
                key,
                RoomPlacement(
                    room=ROOM,
                    layout_id="1" * 32,
                    serial=1,
                    generation=hub_display.frames.generation_of(key),
                    user_placed=True,
                    minimized=True,
                ),
            )
        request: dict[str, object] = {
            "name": "Daily",
            "request": secrets.token_hex(32),
            "proof": secrets.token_hex(32),
            "elements": [{"kind": "text", "content": "daily result"}],
        }
        assert (
            client.post("/reports", json={**request, "client": "forged"}).status_code
            == 422
        )
        reply = client.post("/reports", headers=cron, json=request)
        assert reply.is_success, reply.text
        assert hub_clients.session_of(claimed.connection_id) is None
        receipt = reply.json()
        frame = receipt["frame"]
        generation = hub_display.frames.generation_of(frame)
        try:
            assert not client.get("/frames", headers=cron).is_success
            assert "Daily" not in client.get("/frames", headers=bob).text
            assert hub_display.rooms.receive(
                frame,
                frame,
                RoomPlacement(
                    room=ROOM,
                    layout_id="1" * 32,
                    serial=1,
                    generation=generation,
                    user_placed=True,
                    minimized=True,
                ),
            )
            assert client.post(
                "/reports",
                headers=alice,
                json={**receipt, "elements": [{"kind": "text", "content": "renewed"}]},
            ).is_success
            assert not client.get("/frames", headers=cron).is_success
            for reader, peer in ((bob, "Alice"), (alice, "Bob")):
                response = client.get("/frames", headers=reader)
                assert response.is_success, response.text
                frames = response.json()["frames"]
                [panel] = [f for f in frames if f["provenance"]["client"] == peer]
                assert panel["minimized"]
                assert (
                    "test_save"
                    in client.get("/frames/" + panel["frame_id"], headers=reader).text
                )
                [report] = [f for f in frames if f["title"].startswith("Daily")]
                assert report["minimized"]
                page = client.get("/frames/" + report["frame_id"], headers=reader)
                assert page.is_success and "renewed" in page.text
                compatibility = client.get("/display/frames", headers=reader)
                assert compatibility.is_success
                for secret in (
                    request["proof"],
                    request["request"],
                    receipt["token"],
                    receipt["frame"],
                    ORIGIN.session,
                    "forged",
                ):
                    assert isinstance(secret, str)
                    assert secret not in response.text + page.text + compatibility.text
                assert (
                    report["provenance"]
                    == page.json()["provenance"]
                    == {"host": LocalHost.name(), "client": expected, "passive": True}
                )
            _verify_restoration(frame, expected)
            hub_display.rooms.connected("replacement")
            assert not client.get("/frames", headers=bob).is_success
        finally:
            assert isinstance(
                hub_display.frames.end_frame(frame, SceneId(frame), generation),
                FrameEnded,
            )
            for name, headers in (("alice-panel", alice), ("bob-panel", bob)):
                client.delete("/scenes/" + name, headers=headers)
            hub_display.rooms.connected("")


def _verify_restoration(frame: str, expected: str) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    display = store.display
    ops = make_facade(
        factory=store,
        display_port=ForbiddenPort(),
        rooms=RoomAccess(display, display.rooms),
    )
    ops.reports.restore()
    reader = Resident(store, "Restored reader")
    reader.move(ROOM)
    assert "Daily" not in reader.client.get("/frames").text
    assert display.rooms.receive(
        frame,
        frame,
        RoomPlacement(
            room=ROOM,
            layout_id="c" * 32,
            generation=display.frames.generation_of(frame),
            serial=1,
            user_placed=True,
            minimized=True,
        ),
    )
    frames = reader.client.get("/frames").json()["frames"]
    [report] = [item for item in frames if item["provenance"]["passive"]]
    page = reader.client.get("/frames/" + report["frame_id"])
    assert page.is_success and "renewed" in page.text
    assert page.json()["provenance"] == {
        "host": LocalHost.name(),
        "client": expected,
        "passive": True,
    }
    assert page.json()["minimized"]
