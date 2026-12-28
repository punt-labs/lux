"""Nothing that names a repository is logged above DEBUG."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from punt_lux.kernel.home_paths import LuxHome
from punt_lux_files import BrowserState
from punt_lux_files.remembered_view import RememberedView
from punt_lux_files.repository_browser import RepositoryBrowser

if TYPE_CHECKING:
    import pytest


def _loud(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.levelno > logging.DEBUG
    )


def test_a_failed_listing_is_logged_once_and_names_no_folder(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "secret-project"
    root.mkdir()
    (root / ".git").write_text("gitdir: /nowhere\n")
    (root / "README.md").write_text("x")
    home = LuxHome(tmp_path / "home/.punt-labs/lux")
    (tmp_path / "home").mkdir()
    browser = RepositoryBrowser(root, RememberedView(BrowserState(home), root))
    caplog.set_level(logging.DEBUG)

    browser.open()
    browser.choose("README.md")
    browser.open()

    (line,) = [said for said in _loud(caplog).splitlines() if "git" in said]
    assert "git exited 128" in line
    assert "secret-project" not in _loud(caplog)


def test_a_dropped_saved_entry_names_no_folder(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    home = LuxHome(tmp_path / ".punt-labs/lux")
    home.prepare_root()
    document = {"version": 1, "checkouts": {"/work/secret-project": {}}}
    (home.root / "files.json").write_text(json.dumps(document))
    caplog.set_level(logging.DEBUG)

    BrowserState(home).view(tmp_path)

    assert _loud(caplog)
    assert "secret-project" not in _loud(caplog)
