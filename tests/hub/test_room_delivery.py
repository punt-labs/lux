"""Exercise Room admission at client entry points with private in-memory stores."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from punt_lux.operations.display_reply import DisplayReplied, DisplayReply
from punt_lux.tools import read_tools
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError
from tests.operations.test_room_access import ALICE, SHOW, Placement
from tests.picture_double import picture_payload
from tests.rest._fakes import DEFAULT_CONNECTION, make_client, make_facade


def test_mcp_listing_follows_move(monkeypatch: pytest.MonkeyPatch) -> None:
    p = Placement()
    ops = make_facade(factory=p.factory, rooms=p.access, display_port=p)
    monkeypatch.setattr("punt_lux.tools.tools.OPERATIONS", ops)
    monkeypatch.setattr("punt_lux.tools.tools.scope", lambda: ALICE)
    ops.render(SHOW, scope=ALICE)
    listing = read_tools.list_scenes()
    assert not isinstance(listing, OpError) and len(listing.frames) == 1
    p.move("gold")
    hidden = read_tools.list_scenes()
    assert not isinstance(hidden, OpError) and not hidden.scenes
    p.move("")
    assert isinstance(read_tools.list_scenes(), OpError)


@pytest.mark.parametrize(
    "path", ["/display/frames", "/display/screenshot", "/events", "/errors"]
)
def test_unplaced_reads_never_reach_display(path: str) -> None:
    p = Placement()
    with make_client(factory=p.factory, rooms=p.access) as client:
        assert client.get(path).status_code == 409


def test_unplaced_files_and_subscription() -> None:
    p = Placement()
    with make_client(factory=p.factory, rooms=p.access) as client:
        assert client.post("/files/open", json={"path": "/tmp"}).status_code == 409
    p.move("")
    ops = make_facade(factory=p.factory, rooms=p.access, display_port=p)
    assert isinstance(ops.subscribe("topic", scope=ALICE), OpError)


@pytest.mark.parametrize("path", ["/menus", "/clients"])
def test_unplaced_cannot_enumerate_global_state(path: str) -> None:
    p = Placement()
    with make_client(factory=p.factory, rooms=p.access) as client:
        assert client.get(path).status_code == 409


class Capture(Placement):
    disconnect = True

    def revision_for(self, scope: Scope) -> int:
        return self.serial

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
        assert method == "screenshot"
        assert params == {"room_id": "blue"}
        caller = Scope.in_process(DEFAULT_CONNECTION)
        if self.disconnect:
            del self.seats[caller]
            self.serial += 1
            self.seats[caller] = "blue"
        return DisplayReplied(
            {**picture_payload(), "room_number": 1, "room_name": "Blue"}
        )


def test_rest_screenshot_disconnect_return() -> None:
    p = Capture()
    caller = Scope.in_process(DEFAULT_CONNECTION)
    p.seats[caller] = "blue"
    with make_client(factory=p.factory, rooms=p.access, display_port=p) as client:
        response = client.get("/display/screenshot")
        assert response.status_code == 409
        assert "png" not in response.text
        p.disconnect = False
        assert client.get("/display/screenshot").status_code == 200
