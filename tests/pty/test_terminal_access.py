"""A daemon declaration alone cannot maintain terminal windows."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastmcp.exceptions import ToolError

from punt_lux.hub.frame_end_outcome import FrameEnded
from punt_lux.hub.hub_lifespan import HubLifespan
from punt_lux.hub.hub_store_factory import hub_display, hub_lifecycle
from punt_lux.hub.luxd import build_app
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.pty.listed_session import ListedSession
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.tools import tools, write_tools
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin


def test_cleanup_retains_a_replacement_hubs_key(tmp_path: Path) -> None:
    key = tmp_path / "pty.key"
    TerminalMaintenance.publish(tmp_path)
    replacement = tmp_path / "replacement"
    replacement.write_text("successor")
    replacement.replace(key)
    TerminalMaintenance.retire(tmp_path)
    assert key.read_text() == "successor"
    TerminalMaintenance.publish(tmp_path)
    TerminalMaintenance.retire(tmp_path)
    assert not key.exists()
    TerminalMaintenance.retire(tmp_path)


def test_failed_publication_leaves_no_private_key_copy(tmp_path: Path) -> None:
    key = tmp_path / "pty.key"
    key.mkdir()
    with pytest.raises(OSError):
        TerminalMaintenance.publish(tmp_path)
    assert list(tmp_path.iterdir()) == [key]


def test_maintenance_requires_proof_and_never_grants_a_seat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = HubPaths()
    HubLifespan(paths).record_listening(1)
    identity = ClientIdentity.terminal_daemon(30)
    agent = ClientIdentity(kind="mcp-session", name="unplaced")
    agent_scope = Scope.in_process(agent.connection_id).from_terminal(
        TerminalOrigin("tabc.1")
    )
    monkeypatch.setattr(tools, "scope", lambda: agent_scope)
    text = [{"kind": "text", "id": "test", "content": "test"}]
    window = TerminalScenes().for_session(ListedSession("tabc.1", "work", "running"))
    path = f"/scenes/{window.scene_id}"
    with TestClient(
        build_app(), base_url="http://127.0.0.1:8430", client=("127.0.0.1", 4567)
    ) as client:
        for caller in (
            ClientIdentity(kind="cli", name="unplaced"),
            agent,
            identity,
        ):
            headers = ClientHeaders.to_wire(caller) | {"X-Lux-Room": "a" * 32}
            assert client.get("/scenes", headers=headers).status_code == 409
            refused = client.put(path, headers=headers, json=window.model_dump())
            assert refused.status_code == 409
            if caller.is_terminal_daemon:
                assert client.delete(path, headers=headers).status_code == 409
        headers = ClientHeaders.to_wire(identity) | {"X-Lux-Room": "a" * 32}
        headers["X-Lux-PTY-Key"] = "wrong"
        assert client.get("/scenes", headers=headers).status_code == 409
        key = paths.dir / "pty.key"
        assert key.stat().st_mode & 0o777 == 0o600
        headers["X-Lux-PTY-Key"] = key.read_text()
        assert client.get("/scenes", headers=headers).status_code == 200
        assert client.get("/room", headers=headers).json()["room_id"] is None
        arbitrary = {"scene_id": window.scene_id, "elements": []}
        assert client.put(path, headers=headers, json=arbitrary).status_code == 409
        response = client.put(path, headers=headers, json=window.model_dump())
        assert response.json()["code"] == "push_required"
        with client.websocket_connect("ws://127.0.0.1/ws", headers=headers) as listener:
            listener.receive_json()
            shown = client.put(path, headers=headers, json=window.model_dump())
            assert shown.status_code == 200, shown.text
            inventory = client.get("/scenes", headers=headers).json()
            assert inventory["scenes"][0]["local_id"] == window.scene_id
            frame = ConnectionScopedId.compose(identity.connection_id, window.scene_id)
            assert hub_display.rooms.frame_room(frame) is None
            resident = ClientHeaders.to_wire(ClientIdentity(kind="cli", name="shell"))
            resident.update(TerminalOrigin("tabc.1").to_headers())
            assert client.get("/room", headers=resident).json()["room_id"] is None
            assert client.get("/scenes", headers=resident).status_code == 409
            with pytest.raises(ToolError, match="Room access unavailable"):
                write_tools.show("agent-output", text)
            placement = RoomPlacement(
                layout_id="1" * 32,
                generation=hub_display.frames.generation_of(frame),
                room="b" * 32,
                serial=1,
                minimized=False,
            )
            assert hub_display.rooms.receive(frame, frame, placement)
            assert client.get("/room", headers=resident).json()["room_id"] == "b" * 32
            assert client.get("/scenes", headers=resident).status_code == 200
            assert write_tools.show("agent-output", text) == "shown:agent-output"
            assert len(client.get("/scenes", headers=headers).json()["scenes"]) == 1
            assert client.get("/room", headers=headers).json()["room_id"] is None
            rename = window.model_copy(update={"title": "new title"})
            renamed = client.put(path, headers=headers, json=rename.model_dump())
            assert renamed.status_code == 200
            assert hub_display.rooms.frame_room(frame) == "b" * 32
            forged = ClientHeaders.to_wire(identity)
            assert client.get("/scenes", headers=forged).status_code == 409
            assert client.delete(path, headers=forged).status_code == 409
            assert client.delete("/scenes", headers=headers).status_code == 409
            assert client.delete(path, headers=headers).status_code == 200
            assert client.get("/scenes", headers=resident).status_code == 409
            with pytest.raises(ToolError, match="Room access unavailable"):
                write_tools.show("agent-output", text)
            tools.OPERATIONS.clear_scene(scope=agent_scope, scene_id="agent-output")
            stale = client.put(path, headers=headers, json=window.model_dump())
            assert stale.status_code == 409
            assert client.get("/scenes", headers=headers).json()["scenes"] == []
    for caller in (
        ClientIdentity(kind="cli", name="unplaced"),
        agent,
        ClientIdentity(kind="cli", name="shell"),
        identity,
    ):
        hub_lifecycle.depart(caller.connection_id)


def test_reconcile_cannot_cancel_a_close_owed_to_an_absent_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = HubPaths()
    HubLifespan(paths).record_listening(1)
    identity = ClientIdentity.terminal_daemon(30).model_copy(update={"host": "absent"})
    owner = identity.connection_id
    window = TerminalScenes().for_session(ListedSession("tabc.2", "old", "running"))
    path = f"/scenes/{window.scene_id}"
    headers = ClientHeaders.to_wire(identity)
    headers["X-Lux-PTY-Key"] = (paths.dir / "pty.key").read_text()
    with TestClient(build_app(), base_url="http://127.0.0.1") as client:
        with client.websocket_connect("ws://127.0.0.1/ws", headers=headers) as leg:
            leg.receive_json()
            shown = client.put(path, headers=headers, json=window.model_dump())
            assert shown.status_code == 200
        frame = ConnectionScopedId.compose(owner, window.scene_id)
        assert isinstance(hub_display.frames.end_current(frame), FrameEnded)
        (owed,) = hub_display.frames.owed_ends(owner)
        with client.websocket_connect("ws://127.0.0.1/ws", headers=headers) as leg:
            leg.receive_json()
            stale = client.put(path, headers=headers, json=window.model_dump())
            assert stale.status_code == 409
            assert not hub_display.frames.has_content(frame)
            assert hub_display.frames.acknowledge_end(owner, owed)
            stale = client.put(path, headers=headers, json=window.model_dump())
            assert stale.status_code == 409
    hub_lifecycle.depart(owner)
