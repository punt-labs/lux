"""Exercise the terminal menu's notices through authenticated Room admission."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.hub.hub_store_factory import hub_display, hub_lifecycle
from punt_lux.hub.luxd import build_app
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.pty.daemon_exchange import SessionRefusedError
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.problems_frame import ProblemsFrame
from punt_lux.pty.refusal_frame import RefusalFrame
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.session_callback import SessionCallback
from punt_lux.wire.operations.render import RenderRequest
from punt_lux.wire.stream.launcher_requests import LauncherListing
from tests.client.test_rest_transport import SurfaceTransport
from tests.pty.stub_hub import StubHub

_HELPER = ClientIdentity.terminal_daemon(30)
_OWNER = _HELPER.connection_id
_BROKEN = LauncherListing((), "terminals.toml", 1, ("missing command",))


@pytest.fixture
def helper(tmp_path: Path) -> Iterator[TestClient]:
    TerminalMaintenance.publish(tmp_path)
    headers = ClientHeaders.to_wire(_HELPER)
    headers["X-Lux-PTY-Key"] = (tmp_path / "pty.key").read_text()
    client = TestClient(build_app(), base_url="http://127.0.0.1", headers=headers)
    try:
        with client.websocket_connect("ws://127.0.0.1/ws") as listener:
            listener.receive_json()
            hub_lifecycle.register_callback(
                _OWNER, SessionCallback(id="open", label="Open"), UNOBSERVED
            )
            yield client
    finally:
        for scene in (RefusalFrame.SCENE, ProblemsFrame.SCENE):
            sid = SceneId(ConnectionScopedId.compose(_OWNER, scene))
            if hub_display.scene_roots(sid):
                frame = hub_display.frames.presentation_for(sid).frame_id
                hub_display.frames.end_current(frame)
        hub_lifecycle.depart(_OWNER)
        client.close()


@pytest.fixture
def clients(
    helper: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> TerminalClients:
    ends = EndServer(None)

    def client(_clients: TerminalClients) -> LuxClient:
        transport = _RestTransport(SurfaceTransport(helper), _HELPER, ends)
        return LuxClient(transport, _HELPER)

    monkeypatch.setattr(TerminalClients, "client", client)
    return TerminalClients(ends, tmp_path / "unused")


async def _listing() -> LauncherListing:
    return _BROKEN


def _answer(clients: TerminalClients, scene: str) -> None:
    if scene == ProblemsFrame.SCENE:
        asyncio.run(ProblemsFrame(clients).open(_listing))
    else:
        failure = SessionRefusedError("limit reached")
        asyncio.run(RefusalFrame(clients).show("", failure))


def _notice(scene: str) -> RenderRequest:
    hub = StubHub()
    _answer(hub.clients, scene)
    return hub.scenes[scene]


@pytest.mark.parametrize(
    ("scene", "expected"),
    [(ProblemsFrame.SCENE, "missing command"), (RefusalFrame.SCENE, "limit reached")],
)
def test_click_delivers_notice_once_in_its_room(
    helper: TestClient, clients: TerminalClients, scene: str, expected: str
) -> None:
    path = f"/scenes/{scene}"
    sid = SceneId(ConnectionScopedId.compose(_OWNER, scene))
    for room in ("a" * 32, "b" * 32):
        launch = hub_display.launches.issue(_OWNER, room, "open")
        assert launch
        with WindowLaunch(launch).serving():
            _answer(clients, scene)
        held = hub_display.frames.presentation_for(sid)
        assert held.initial_room == room
        assert any(
            isinstance(line, TextElement) and expected in line.content
            for line in hub_display.scene_roots(sid)
        )
        headers = {"X-Lux-Launch": launch}
        replay = helper.put(path, headers=headers, json=_notice(scene).model_dump())
        assert replay.status_code == 409
        assert helper.get("/room").json()["room_id"] is None


def test_configuration_refresh_finds_only_a_live_notice(
    helper: TestClient, clients: TerminalClients
) -> None:
    frame = ProblemsFrame(clients)
    asyncio.run(frame.open(_listing))
    (held,) = helper.get("/scenes").json()["scenes"]
    assert held["local_id"] == ProblemsFrame.SCENE
    asyncio.run(frame.follow(LauncherListing(())))
    sid = SceneId(held["scene_id"])
    line = hub_display.scene_roots(sid)[-1]
    assert isinstance(line, TextElement) and "No problems now" in line.content
    assert hub_display.frames.presentation_for(sid).frame_id == held["frame_id"]
    hub_display.frames.end_current(held["frame_id"])
    asyncio.run(frame.follow(_BROKEN))
    assert helper.get("/scenes").json()["scenes"] == []


def test_helper_cannot_disguise_an_arbitrary_show(helper: TestClient) -> None:
    notice = _notice(ProblemsFrame.SCENE)
    path = f"/scenes/{notice.scene_id}"
    bad_key = {"X-Lux-PTY-Key": "wrong"}
    denied = helper.put(path, headers=bad_key, json=notice.model_dump())
    assert denied.status_code == 409
    changes: tuple[dict[str, object], ...] = (
        {"title": "Other"},
        {"frame": {"frame_id": "other"}},
        {"elements": []},
        {"elements": [{"kind": "button", "id": "line0", "label": "Run"}]},
        {"elements": [notice.elements[0] | {"tooltip": "extra"}]},
        {"elements": [notice.elements[1]]},
        {"worth_a_look": True},
    )
    for change in changes:
        assert helper.put(path, json=notice.model_dump() | change).status_code == 409
