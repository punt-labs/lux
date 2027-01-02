"""The Hub, as its own process, is stopped and started under a running daemon."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from punt_lux.client.facade import LuxClient
from punt_lux.hub import hub_display
from punt_lux.wire.model.ids import ElementId
from punt_lux.wire.operations import OpError
from tests.files.child_environment import child_environment
from tests.files.rig import FilesRig, FilesRoom
from tests.live_luxd import until

pytestmark = pytest.mark.integration


def _click_when_ready() -> None:
    """In the child Hub, wait for menu synchronization and the parent's click."""
    until(lambda: '"demo-repo"' in FilesRig.menus())
    Path.home().joinpath("menu-ready").touch()
    if sys.stdin.readline().strip() == "open":
        FilesRig.click_menu("demo-repo", FilesRoom.room)
        until(lambda: any("files-" in scene for scene in hub_display.live_scene_ids()))
        (scene,) = [sid for sid in hub_display.live_scene_ids() if "files-" in sid]
        hub_display.resolve(scene, ElementId("page:docs/user-guide.md"))
        Path.home().joinpath("page-ready").touch()


def serve_test_hub() -> None:
    from punt_lux.hub.luxd import main

    with FilesRoom.placed():
        threading.Thread(target=_click_when_ready, daemon=True).start()
        main()


def _hub(home: Path) -> subprocess.Popen[bytes]:
    (home / "menu-ready").unlink(missing_ok=True)
    (home / "page-ready").unlink(missing_ok=True)
    code = (
        "from tests.files.test_daemon_restarts import serve_test_hub\n"
        "serve_test_hub()\n"
    )
    with (home / "hub.log").open("ab") as log:
        return subprocess.Popen(
            [sys.executable, "-c", code, "--port", "0"],
            env=child_environment(HOME=str(home)),
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
        )


def _files_scenes(person: LuxClient) -> int:
    listed = asyncio.run(person.scene.ls())
    assert not isinstance(listed, OpError), listed
    return sum(scene.local_id.startswith("files-") for scene in listed.scenes)


def _open_from_menu(person: LuxClient, hub: subprocess.Popen[bytes]) -> None:
    assert _files_scenes(person) == 0
    assert hub.stdin is not None
    hub.stdin.write(b"open\n")
    hub.stdin.close()


def _until_shown(rig: FilesRig, hub: subprocess.Popen[bytes]) -> None:
    """Wait for the frame; if it never comes, fail with what was logged."""
    home = rig.repo.parent
    path = home / ".punt-labs/lux/hub.port"
    try:
        until(lambda: path.exists() and path.read_text().strip().isdigit())
        person = rig.person()
        until((home / "menu-ready").exists)
        _open_from_menu(person, hub)
        until(lambda: _files_scenes(person) == 1)
        until((home / "page-ready").exists)
    except AssertionError as error:
        shared = home / ".punt-labs/lux/logs/lux.log"
        logs = (shared, home / "hub.log", home / "daemon.log")
        said = "\n".join(
            log.read_text(errors="replace") for log in logs if log.exists()
        )
        error.add_note(f"Files restart logs:\n{said}")
        raise


def test_after_a_hub_restart_a_click_restores_the_saved_page() -> None:
    with tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as directory:
        home = Path(directory)
        rig = FilesRig(home)
        rig.enable()
        rig.save_open_at("docs/user-guide.md")
        rig.start()
        time.sleep(3)  # no Hub yet: the daemon waits for one
        hub = _hub(home)
        try:
            _until_shown(rig, hub)

            hub.terminate()
            hub.wait(timeout=20)
            (home / ".punt-labs/lux/hub.port").unlink(missing_ok=True)
            hub = _hub(home)
            _until_shown(rig, hub)
            assert '"docs/user-guide.md"' in rig.saved()
        finally:
            rig.stop()
            hub.terminate()
            hub.wait(timeout=20)
