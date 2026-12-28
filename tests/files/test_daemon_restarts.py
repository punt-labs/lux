"""The Hub, as its own process, is stopped and started under a running daemon."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.error
from pathlib import Path

import pytest

from tests.files.child_environment import child_environment
from tests.files.rig import FilesRig
from tests.live_luxd import http_get, until

pytestmark = pytest.mark.integration


def _hub(home: Path) -> subprocess.Popen[bytes]:
    code = "from punt_lux.hub.luxd import main; main()"
    with (home / "hub.log").open("ab") as log:
        return subprocess.Popen(
            [sys.executable, "-c", code, "--port", "0"],
            env=child_environment(HOME=str(home)),
            stdout=log,
            stderr=log,
        )


def _port(home: Path) -> int:
    path = home / ".punt-labs/lux/hub.port"
    until(lambda: path.exists() and path.read_text().strip().isdigit())
    port = int(path.read_text())
    until(lambda: _is_up(port))
    return port


def _is_up(port: int) -> bool:
    try:
        http_get(port, "/menus")
    except urllib.error.URLError:
        return False
    return True


def _files_scenes(port: int) -> int:
    scenes = json.loads(http_get(port, "/scenes"))["scenes"]
    return sum(scene["local_id"].startswith("files-") for scene in scenes)


def _until_shown(home: Path, port: int) -> None:
    """Wait for the frame; if it never comes, fail with what was logged."""
    try:
        until(lambda: _files_scenes(port) == 1)
    except AssertionError as error:
        shared = home / ".punt-labs/lux/logs/lux.log"
        logs = (shared, home / "hub.log", home / "daemon.log")
        said = "\n".join(log.read_text(errors="replace") for log in logs)
        raise AssertionError(f"no Files frame on the Hub:\n{said}") from error


def test_an_open_frame_returns_after_a_hub_restart() -> None:
    with tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as directory:
        home = Path(directory)
        rig = FilesRig(home)
        rig.enable()
        rig.save_open_at("docs/user-guide.md")
        rig.start()
        time.sleep(3)  # no Hub yet: the daemon waits for one
        hub = _hub(home)
        try:
            port = _port(home)
            _until_shown(home, port)

            hub.terminate()
            hub.wait(timeout=20)
            (home / ".punt-labs/lux/hub.port").unlink(missing_ok=True)
            hub = _hub(home)
            port = _port(home)

            _until_shown(home, port)
            assert '"docs/user-guide.md"' in rig.saved()
        finally:
            rig.stop()
            hub.terminate()
            hub.wait(timeout=20)
