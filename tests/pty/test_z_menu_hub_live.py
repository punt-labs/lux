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

from punt_lux.hub.replicator_instance import hub_callback_router
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_requests import ListRequest
from tests.live_luxd import http_get, leaf_id, running_luxd, until
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration


def _local_ids(port: int) -> list[str]:
    scenes = json.loads(http_get(port, "/scenes"))["scenes"]
    return [scene["local_id"] for scene in scenes]


def _folders(port: int) -> dict[str, list[str]]:
    return {
        folder["label"]: [item["label"] for item in folder["items"]]
        for menu in json.loads(http_get(port, "/menus"))["menus"]
        if menu["label"] == "Services"
        for host in menu["items"]
        for folder in host["items"]
    }


def _exercise_folders(port: int, state: Path) -> None:
    path = state / "terminals.toml"
    entries = (
        '[[launcher]]\nname="Plain"\n'
        '[[launcher]]\nname="Editor"\nfolder="Tools"\n'
        '[[launcher]]\nname="Files"\nfolder="Tools"\ncommand="sleep 60"\n'
    )
    path.write_text(entries)
    until(lambda: "Plain" in http_get(port, "/menus"), timeout=8)
    until(
        lambda: (
            "Files" in http_get(port, "/menus") or "problem" in http_get(port, "/menus")
        ),
        timeout=8,
    )
    assert _folders(port) == {
        "Terminals": ["New terminal", "Plain"],
        "Tools": ["Editor", "Files"],
    }
    leaf = leaf_id(port, "Files")
    assert hub_callback_router.route(CallbackInvocation.from_menu_id(leaf)) == "routed"
    until(lambda: len(_local_ids(port)) == 3, timeout=8)
    running = set(_local_ids(port))
    path.write_text(entries.replace("Tools", "Development"))
    until(lambda: "Tools" not in _folders(port), timeout=8)
    assert _folders(port)["Development"] == ["Editor", "Files"]
    assert leaf_id(port, "Files") == leaf
    path.write_text(entries.replace('folder="Tools"\n', ""))
    until(lambda: "Development" not in _folders(port), timeout=8)
    assert _folders(port) == {"Terminals": ["New terminal", "Editor", "Files", "Plain"]}
    assert set(_local_ids(port)) == running


def test_daemon_registers_menu_before_any_terminal_and_services_click() -> None:
    with (
        tempfile.TemporaryDirectory(prefix="lxmenu-", dir="/tmp") as directory,
        running_luxd() as port,
    ):
        home = Path(directory)
        state = home / ".punt-labs/lux"
        state.mkdir(parents=True)
        (state / "hub.port").write_text(str(port))
        path = home / "pty/p.sock"
        env = {**os.environ, "HOME": str(home)}
        env.pop("LUX_PTY_NO_MENU", None)
        process = subprocess.Popen(
            [sys.executable, "-m", "punt_lux.pty", "--socket", str(path)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            until(lambda: "New terminal" in http_get(port, "/menus"), timeout=8)
            client = WireClient(path)
            try:
                client.request(HelloRequest(1, WIRE_VERSION, snapshot_version()))
                listing = client.request(ListRequest(2))
                assert isinstance(listing, SuccessReply)
                assert listing.result["sessions"] == []
            finally:
                client.close()
            assert json.loads(http_get(port, "/scenes"))["scenes"] == []
            leaf = leaf_id(port, "New terminal")
            assert (
                hub_callback_router.route(CallbackInvocation.from_menu_id(leaf))
                == "routed"
            )
            until(lambda: len(_local_ids(port)) == 1, timeout=8)
            assert _local_ids(port)[0].startswith("terminal-")
            assert (
                hub_callback_router.route(CallbackInvocation.from_menu_id(leaf))
                == "routed"
            )
            until(lambda: len(set(_local_ids(port))) == 2, timeout=8)
            _exercise_folders(port, state)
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
