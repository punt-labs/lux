"""Drive headless blackboard authorization through the assembled Hub."""

from __future__ import annotations

import httpx
import pytest

from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from tests.hub.test_mcp_transport import _running_luxd
from tests.placed_terminal import ORIGIN, ROOM, place, placed_terminal


@pytest.mark.integration
def test_headless_board_follows_the_actual_terminal() -> None:
    identity = ClientIdentity(kind="cli", name="board-writer")
    headers = ClientHeaders.to_wire(identity) | ORIGIN.to_headers()
    post = {"kind": "failure", "request_id": "job-1", "payload": {"test": "save"}}
    with (
        _running_luxd() as port,
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}", headers=headers, trust_env=False
        ) as client,
    ):
        assert client.get("/board").status_code == 409
        with placed_terminal():
            assert client.get("/room").json()["room_id"] == ROOM
            receipt = client.post("/board", json=post)
            assert receipt.status_code == 200, receipt.text
            (row,) = receipt.json()["rows"]
            assert row["room_id"] == ROOM
            assert row["layout_id"] == "1" * 32
            assert row["author"] and row["author"] != identity.name
            assert client.post("/board", json=post).json() == receipt.json()
            place("b" * 32, serial=2)
            assert client.get("/board").json()["rows"] == []
            assert client.get("/board", params={"room_id": ROOM}).status_code == 422
            place(ROOM, serial=3)
            assert client.get("/board").json()["rows"] == [row]
        assert client.get("/board").status_code == 409
