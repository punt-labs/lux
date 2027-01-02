"""Real assembled Hub and daemon: launcher registers cold and services push clicks."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.hub_store_factory import hub_display
from punt_lux.hub.replicator_instance import hub_callback_menus, hub_callback_router
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_requests import ListRequest
from tests.live_luxd import running_luxd, until
from tests.pty.private_account import private_account
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration


def _local_ids() -> list[str]:
    return [
        ConnectionScopedId.from_composed(sid).local_id
        for sid in hub_display.live_scene_ids()
    ]


def _menus() -> str:
    return json.dumps(hub_callback_menus.callback_menu_wire())


def _leaf(label: str) -> str:
    menus = json.loads(_menus())
    while menus:
        item = menus.pop()
        if item["label"] == label and "id" in item:
            return str(item["id"])
        menus.extend(item.get("items", []))
    raise AssertionError(label)


def _folders() -> dict[str, list[str]]:
    return {
        folder["label"]: [item["label"] for item in folder["items"]]
        for menu in json.loads(_menus())
        if menu["label"] == "Services"
        for host in menu["items"]
        for folder in host["items"]
    }


def _exercise_folders(state: Path) -> None:
    path = state / "terminals.toml"
    entries = (
        '[[launcher]]\nname="Plain"\n'
        '[[launcher]]\nname="Editor"\nfolder="Tools"\n'
        '[[launcher]]\nname="Files"\nfolder="Tools"\ncommand="sleep 60"\n'
    )
    path.write_text(entries)
    until(lambda: "Plain" in _menus(), timeout=8)
    until(lambda: "Files" in _menus() or "problem" in _menus(), timeout=8)
    assert _folders() == {
        "Terminals": ["New terminal", "Plain"],
        "Tools": ["Editor", "Files"],
    }
    leaf = _leaf("Files")
    assert hub_callback_router.route(CallbackInvocation.from_menu_id(leaf)) == "routed"
    until(lambda: len(_local_ids()) == 3, timeout=8)
    running = set(_local_ids())
    path.write_text(entries.replace("Tools", "Development"))
    until(lambda: _folders().get("Development") == ["Editor", "Files"], timeout=8)
    assert "Tools" not in _folders()
    assert _folders()["Development"] == ["Editor", "Files"]
    # The old destination must no longer dispatch a queued click.
    assert _leaf("Files") != leaf
    assert hub_callback_router.route(CallbackInvocation.from_menu_id(leaf)) != "routed"
    path.write_text(entries.replace('folder="Tools"\n', ""))
    until(lambda: "Files" in _folders().get("Terminals", []), timeout=8)
    assert _folders() == {"Terminals": ["New terminal", "Editor", "Files", "Plain"]}
    assert set(_local_ids()) == running


def _exercise_projects(state: Path) -> None:
    roots = (state / "lux", state / "biff")
    for root in roots:
        root.mkdir()
    (state / "terminals.toml").write_text(
        "".join(
            f'[[launcher]]\nname="Git"\nproject="{root}"\ncommand="pwd > launched"\n'
            for root in roots
        )
    )
    until(lambda: "Projects" in _menus() or "problem" in _menus(), timeout=8)
    until(lambda: _menus().count('"Git"') == 2, timeout=8)
    menus = json.loads(_menus())
    leaves = {
        project["label"]: leaf["id"]
        for menu in menus
        if menu["label"] == "Projects"
        for project in menu["items"]
        for leaf in project["items"]
        if leaf["label"] == "Git"
    }
    assert set(leaves) == {"lux", "biff"}
    assert _folders() == {"Terminals": ["New terminal"]}
    for root in roots:
        leaf = CallbackInvocation.from_menu_id(leaves[root.name])
        assert hub_callback_router.route(leaf) == "routed"
        _check_directory(root)


def _check_directory(root: Path) -> None:
    marker = root / "launched"
    until(lambda: marker.exists() and bool(marker.read_text()), timeout=8)
    assert Path(marker.read_text().strip()).samefile(root)


def test_daemon_registers_menu_before_any_terminal_and_services_click() -> None:
    with (
        tempfile.TemporaryDirectory(prefix="lxmenu-", dir="/tmp") as directory,
        running_luxd() as port,
    ):
        home = Path(directory)
        state = home / ".punt-labs/lux"
        state.mkdir(parents=True)
        TerminalMaintenance.publish(state)
        (state / "hub.port").write_text(str(port))
        path = home / "pty/p.sock"
        env = {
            **os.environ,
            **private_account(home),
            "XDG_RUNTIME_DIR": directory,
            "LUX_SOCKET": str(home / "display.sock"),
            "LUX_PTY_SOCKET": str(path),
        }
        env.pop("LUX_PTY_NO_MENU", None)
        process = subprocess.Popen(
            [sys.executable, "-m", "punt_lux.pty", "--socket", str(path)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            until(lambda: "New terminal" in _menus(), timeout=30)
            client = WireClient(path)
            try:
                client.request(HelloRequest(1, WIRE_VERSION, snapshot_version()))
                listing = client.request(ListRequest(2))
                assert isinstance(listing, SuccessReply)
                assert listing.result["sessions"] == []
            finally:
                client.close()
            assert _local_ids() == []
            leaf = _leaf("New terminal")
            click = RemoteEventHandlerInvocation(
                element_id=leaf, action="menu", value={"room": "a" * 32}
            )
            HubInteractionDispatch.dispatch(
                RemoteEventHandlerInvocation.from_dict(click.to_dict())
            )
            until(lambda: len(_local_ids()) == 1, timeout=8)
            (sid,) = hub_display.live_scene_ids()
            window = hub_display.frames.presentation_for(sid)
            assert window.initial_room == "a" * 32
            assert window.launch_seat
            assert _local_ids()[0].startswith("terminal-")
            assert (
                hub_callback_router.route(CallbackInvocation.from_menu_id(leaf))
                == "routed"
            )
            until(lambda: len(set(_local_ids())) == 2, timeout=8)
            _exercise_folders(state)
            _exercise_projects(state)
            assert process.poll() is None
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
            assert process.stderr is not None
            errors = process.stderr.read().decode()
            process.stderr.close()
            assert process.returncode == 0, errors
            assert not path.exists()
