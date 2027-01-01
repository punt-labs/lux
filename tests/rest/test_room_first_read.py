"""Exercise first-contact Room reads through the production Hub facade."""

from __future__ import annotations

import asyncio
import json
import os
from typing import TYPE_CHECKING

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from punt_lux.cli.frame import frame_app
from punt_lux.client.facade import LuxClient
from punt_lux.client.rest_loopback import LoopbackTransport
from punt_lux.hub import hub_clients, hub_display, hub_lifecycle
from punt_lux.hub.hub_composition import HubComposition
from punt_lux.hub.room_writer import WriterSocket
from punt_lux.kernel.client_host import ClientHost
from punt_lux.operations.display_reply import DisplayReplied
from punt_lux.rest.app import RestSurface
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.room_frames import RoomFrames
from tests.client.test_rest_transport import SurfaceTransport
from tests.picture_double import picture_payload
from tests.placed_terminal import ORIGIN, ROOM, place, placed_terminal
from tests.rest._fakes import StubPort

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping


class Capture(StubPort):
    def __init__(self) -> None:
        super().__init__(DisplayReplied({}))
        self.move = False

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReplied:
        assert method == "screenshot" and params == {"room_id": ROOM}
        if self.move:
            place("b" * 32, serial=2)
            place(ROOM, serial=3)
        return DisplayReplied({**picture_payload(), "room_number": 1, "room_name": "A"})


@pytest.fixture
def capture(monkeypatch: pytest.MonkeyPatch) -> Capture:
    port = Capture()
    monkeypatch.setattr(HubComposition, "display_port", staticmethod(lambda: port))
    return port


@pytest.fixture
def reader(capture: Capture) -> Iterator[TestClient]:
    app = FastAPI()
    RestSurface(HubComposition.operations()).mount(app)
    before = set(hub_clients.sessions())
    hub_display.rooms.connected("")
    try:
        with (
            placed_terminal(),
            TestClient(
                app, base_url="http://127.0.0.1:8430", client=("127.0.0.1", 4567)
            ) as client,
        ):
            yield client
    finally:
        HubComposition.sharing().peers.expect("", ())
        for owner in set(hub_clients.sessions()) - before:
            hub_lifecycle.depart(owner)
        hub_display.rooms.connected("")


_CLI = ClientIdentity(kind="cli", name="first-read")
_HEADERS = ClientHeaders.to_wire(_CLI) | ORIGIN.to_headers()


_READS = ["/scenes", "/display/frames", "/display/screenshot", "/frames"]


@pytest.mark.parametrize("path", _READS)
def test_first_read_without_registration(reader: TestClient, path: str) -> None:
    before = set(hub_clients.sessions())
    response = reader.get(path, headers=_HEADERS)
    assert response.status_code == 200, response.text
    if path == "/display/screenshot":
        assert response.json()["png"] == picture_payload()["png"]
    elif path == "/scenes":
        names = {scene["local_id"] for scene in response.json()["scenes"]}
        assert f"terminal-{ORIGIN.session}" in names
    else:
        assert any(frame["title"] == "Terminal" for frame in response.json()["frames"])
    assert set(hub_clients.sessions()) == before


@pytest.mark.parametrize("path", _READS)
@pytest.mark.parametrize("mismatch", ["identity", "peer"])
def test_live_reader_must_match_record(
    reader: TestClient, path: str, mismatch: str
) -> None:
    stored = (
        _CLI.model_copy(update={"friendly": "Original"})
        if mismatch == "identity"
        else _CLI
    )
    assert stored.connection_id == _CLI.connection_id
    host = ClientHost("127.0.0.2" if mismatch == "peer" else "127.0.0.1")
    hub_lifecycle.identify(stored.connection_id, stored, host)
    before = hub_clients.session_of(stored.connection_id)
    response = reader.get(path, headers=_HEADERS | {"X-Forwarded-For": host.address})
    assert response.status_code == (404 if path == "/frames" else 409)
    assert hub_clients.session_of(stored.connection_id) is before


@pytest.mark.parametrize("mismatch", ["identity", "peer"])
def test_room_lookup_cannot_rewrite_a_live_reader(
    reader: TestClient, mismatch: str
) -> None:
    stored = (
        _CLI.model_copy(update={"friendly": "Original"})
        if mismatch == "identity"
        else _CLI
    )
    host = ClientHost("127.0.0.2" if mismatch == "peer" else "127.0.0.1")
    hub_lifecycle.identify(stored.connection_id, stored, host)
    before = hub_clients.session_of(stored.connection_id)
    headers = _HEADERS | {"X-Forwarded-For": host.address}
    status = reader.get("/room", headers=headers)
    reads = [reader.get(path, headers=headers).status_code for path in _READS]
    assert reads == [409, 409, 409, 404]
    assert status.json() == {"room_id": None, "local": [], "remote": []}
    assert hub_clients.session_of(stored.connection_id) is before


def test_room_lookup_requires_observed_loopback(reader: TestClient) -> None:
    with TestClient(
        reader.app, base_url="http://127.0.0.1:8430", client=("192.0.2.1", 4567)
    ) as other:
        response = other.get("/room", headers=_HEADERS)
        assert response.json() == {"room_id": None, "local": [], "remote": []}
        assert hub_clients.session_of(_CLI.connection_id) is None


@pytest.mark.parametrize("path", _READS)
@pytest.mark.parametrize(
    ("peer", "server"),
    [("192.0.2.1", "127.0.0.1"), ("127.0.0.1", "192.0.2.1")],
)
def test_reader_requires_local_socket(
    reader: TestClient, path: str, peer: str, server: str
) -> None:
    with TestClient(
        reader.app, base_url=f"http://{server}:8430", client=(peer, 4568)
    ) as other:
        headers = _HEADERS | {"Host": "localhost", "X-Forwarded-For": "127.0.0.1"}
        response = other.get(path, headers=headers)
        assert response.status_code == (404 if path == "/frames" else 409)
        assert hub_clients.session_of(_CLI.connection_id) is None


def test_same_local_identity_can_use_a_new_client_port(reader: TestClient) -> None:
    assert reader.get("/room", headers=_HEADERS).json()["room_id"] == ROOM
    with TestClient(
        reader.app, base_url="http://127.0.0.1:8430", client=("127.0.0.1", 4568)
    ) as other:
        assert other.get("/scenes", headers=_HEADERS).status_code == 200


def test_frame_inspection_creates_no_read_lease(reader: TestClient) -> None:
    frame = reader.get("/display/frames", headers=_HEADERS).json()["frames"][0]
    path = "/frames/" + frame["frame_id"]
    assert reader.get(path, headers=_HEADERS).status_code == 200
    assert hub_clients.session_of(_CLI.connection_id) is None
    assert reader.get(path).status_code == 401


def test_cli_and_sdk_first_contact(
    reader: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setenv("LUX_TERM_SESSION", ORIGIN.session)
    transport = SurfaceTransport(reader)

    def published(_timeout: float) -> SurfaceTransport:
        return transport

    monkeypatch.setattr(LoopbackTransport, "published", staticmethod(published))
    before = set(hub_clients.sessions())
    result = CliRunner().invoke(frame_app, ["ls", "--json"])
    assert result.exit_code == 0, result.output
    listing = asyncio.run(LuxClient.connect().frame.ls())
    assert isinstance(listing, RoomFrames)
    assert listing.model_dump(mode="json") == json.loads(result.stdout)
    assert set(hub_clients.sessions()) == before


def test_capture_only_app_has_no_lease(reader: TestClient) -> None:
    app = ClientIdentity(kind="app", name="capture-only")
    headers = ClientHeaders.to_wire(app) | ORIGIN.to_headers()
    assert reader.get("/display/screenshot", headers=headers).status_code == 200
    assert hub_clients.session_of(app.connection_id) is None


def test_capture_cannot_outlive_placement(reader: TestClient, capture: Capture) -> None:
    capture.move = True
    response = reader.get("/display/screenshot", headers=_HEADERS)
    assert response.status_code == 409 and "png" not in response.text


def test_partial_listing_uses_observed_socket(
    reader: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def owner(socket: WriterSocket) -> int:
        assert socket.endpoint == "127.0.0.1:4567->127.0.0.1:8430"
        return os.getpid()

    monkeypatch.setattr(WriterSocket, "owner", owner)
    HubComposition.sharing().peers.expect("1" * 32, ("2" * 32,))
    legacy = reader.get("/display/frames", headers=_HEADERS)
    assert legacy.status_code == 200, legacy.text
    assert hub_clients.session_of(_CLI.connection_id) is None
    listing = reader.get("/frames", headers=_HEADERS)
    assert listing.json()["coverage"] == "partial"
    frame = listing.json()["frames"][0]
    assert legacy.json()["frames"][0]["frame_id"] == frame["frame_id"]


def test_identity_alone_cannot_supply_placement(reader: TestClient) -> None:
    assert reader.get("/room", headers=_HEADERS).json()["room_id"] == ROOM
    for path in ("/scenes", "/display/frames", "/display/screenshot"):
        capture = path == "/display/screenshot"
        for headers, status in (
            (ClientHeaders.to_wire(_CLI) | {"X-Lux-Room": ROOM}, 409),
            (_HEADERS | {TerminalOrigin.HEADER: "deadbeef.1"}, 409),
            (_HEADERS | {"X-Lux-Client-Lease-Ttl": "bad"}, 422 if capture else 409),
            (ORIGIN.to_headers(), 401 if capture else 409),
        ):
            assert reader.get(path, headers=headers).status_code == status
