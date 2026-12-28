"""Nothing that names a repository is logged above DEBUG."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from punt_lux.kernel.home_paths import LuxHome
from punt_lux_files import BrowserState, FolderTree

if TYPE_CHECKING:
    import pytest


def _loud(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.levelno > logging.DEBUG
    )


def test_a_failed_listing_names_no_folder(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "secret-project"
    root.mkdir()
    (root / ".git").write_text("gitdir: /nowhere\n")
    caplog.set_level(logging.DEBUG)

    FolderTree.of(root)

    assert _loud(caplog)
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
