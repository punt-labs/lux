"""A file that is slow to read neither stalls the connection nor loses its turn."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from punt_lux_files import repository_browser
from punt_lux_files.page import Page
from tests.files.rig import FilesRig, FilesRoom, daemon_in_this_process
from tests.live_luxd import running_luxd, until

pytestmark = pytest.mark.integration


def test_clicks_wait_their_turn_behind_a_slow_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    readers: list[int] = []

    class SlowGuide:
        @staticmethod
        def read(root: Path, path: str, *, hidden: bool = False) -> Page:
            if path == "docs/user-guide.md":
                readers.append(threading.get_ident())
                time.sleep(2)
            return Page.read(root, path, hidden=hidden)

    with running_luxd() as port, FilesRoom.placed():
        rig = FilesRig(tmp_path, port)
        rig.enable()
        monkeypatch.setenv("HOME", str(tmp_path))
        with daemon_in_this_process() as loop_thread:
            rig.choose_entry()
            until(lambda: rig.shows("page:README.md"))
            monkeypatch.setattr(repository_browser, "Page", SlowGuide)

            rig.interact("page:README.md", "link_clicked", "docs/user-guide.md")
            rig.click("forward")
            rig.click("back")

            # Back ran after the slow link, so it returned from the guide.
            until(lambda: len(readers) >= 1)
            until(lambda: '"at": 0' in rig.saved() and "user-guide" in rig.saved())
            until(lambda: rig.shows("page:README.md"))
        assert loop_thread not in readers
