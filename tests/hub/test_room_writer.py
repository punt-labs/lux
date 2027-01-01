"""A board writer is one process, independent of client and Room labels."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.room_writer import RoomWriter, WriterSocket
from punt_lux.kernel.client_host import ClientHost
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from tests.rest._fakes import DEFAULT_CONNECTION, make_client


@pytest.mark.parametrize(
    ("host", "selector"), [("127.0.0.1", "-iTCP@127.0.0.1"), ("[::1]", "-iTCP@[::1]")]
)
def test_owner_requires_only_the_observed_family(
    monkeypatch: pytest.MonkeyPatch, host: str, selector: str
) -> None:
    peer = WriterSocket(f"{host}:222->{host}:333")

    def listing(args: tuple[str, ...], **_options: object) -> str:
        assert [arg for arg in args if arg.startswith("-iTCP")] == [selector]
        return f"p11\nn{peer.endpoint}"

    monkeypatch.setattr(subprocess, "check_output", listing)
    assert peer.owner() == 11


def test_two_processes_holding_the_same_socket_are_ambiguous() -> None:
    peer = WriterSocket("127.0.0.1:222->127.0.0.1:333")
    with pytest.raises(ValueError):
        peer.unique_owner(f"p11\nn{peer.endpoint}\np12\nn{peer.endpoint}")


def test_process_lookup_cannot_bridge_a_disconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rooms = placed()
    scope = Scope.in_process(DEFAULT_CONNECTION)

    def identify(_scope: Scope) -> str:
        rooms.disconnected(DEFAULT_CONNECTION)
        return "old-process"

    monkeypatch.setattr(RoomWriter, "identify", identify)
    with rooms.hold(scope) as seat:
        assert seat is None


if TYPE_CHECKING:
    from punt_lux.hub.room_placement import RoomPlacements


def placed() -> RoomPlacements:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory)
    assert client.put(
        "/scenes/w",
        json={
            "scene_id": "w",
            "elements": [{"kind": "text", "id": "a", "content": "writer"}],
        },
    ).is_success
    (sid,) = factory.display.live_scene_ids()
    rooms = factory.display.rooms
    assert rooms.receive(
        sid,
        sid,
        RoomPlacement(
            generation=factory.display.frames.generation_of(sid),
            room="b" * 32,
            layout_id="a" * 32,
            serial=1,
            minimized=False,
            user_placed=True,
        ),
    )
    return rooms


def test_hold_returns_board_seat_only_for_a_known_process() -> None:
    rooms = placed()
    with rooms.hold(Scope.in_process(DEFAULT_CONNECTION)) as seat:
        assert seat is not None
        room, author, layout = seat
        assert room == "b" * 32 and layout == "a" * 32
        assert author and author != "rest-test" and author != str(DEFAULT_CONNECTION)
    for scope in (
        Scope.observed(DEFAULT_CONNECTION, ClientHost("127.0.0.1")),
        Scope.on_behalf_of(DEFAULT_CONNECTION),
        Scope.client_side(DEFAULT_CONNECTION),
    ):
        with rooms.hold(scope) as denied:
            assert denied is None


def test_same_declared_client_in_two_processes_has_two_authors() -> None:
    rooms = placed()
    scope = Scope.observed(DEFAULT_CONNECTION, ClientHost("127.0.0.1"))

    def read(peer: socket.socket) -> str:
        observed = scope.from_socket(
            {"client": peer.getpeername(), "server": peer.getsockname()}
        )
        with rooms.hold(observed) as seat:
            assert seat is not None
            return seat.author

    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(5)
        port = server.getsockname()[1]
        actual = ""
        for _ in range(2):
            with (
                socket.create_connection(server.getsockname()) as client,
                server.accept()[0] as local,
            ):
                assert client.getsockname() == local.getpeername()
                actual = read(local)
                with rooms.hold(Scope.in_process(DEFAULT_CONNECTION)) as own:
                    assert own is not None and actual == own.author
        script = (
            "import socket,sys\n"
            's=socket.create_connection(("127.0.0.1",int(sys.argv[1])))\n'
            "s.recv(1)"
        )
        with subprocess.Popen(
            [sys.executable, "-c", script, str(port)], env=dict(os.environ)
        ) as worker:
            with server.accept()[0] as remote:
                assert read(remote) != actual
            assert worker.wait(timeout=5) == 0
