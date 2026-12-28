"""ScreenshotFolder -- the picture is kept privately on the caller's machine."""

from __future__ import annotations

import io
import os
import stat
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from PIL import Image

from punt_lux.cli.screenshot_folder import ScreenshotFolder
from tests.picture_double import picture

if TYPE_CHECKING:
    from collections.abc import Callable


def test_the_picture_is_written_whole_and_owner_only(tmp_path: Path) -> None:
    path = ScreenshotFolder(tmp_path / "lux" / "shots").keep(picture())

    assert path.parent == tmp_path / "lux" / "shots"
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with Image.open(io.BytesIO(path.read_bytes())) as shot:
        assert shot.size == (4, 2)


def test_a_folder_this_user_does_not_own_is_refused(tmp_path: Path) -> None:
    folder = ScreenshotFolder(tmp_path / "shots")

    with (
        patch("punt_lux.cli.screenshot_folder.os.getuid", lambda: -1),
        pytest.raises(PermissionError, match="owned"),
    ):
        folder.keep(picture())

    assert not (tmp_path / "shots").exists()


def test_the_folder_sits_beside_the_display_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUX_SOCKET", str(tmp_path / "display.sock"))

    path = ScreenshotFolder.beside_display_socket().keep(picture())

    assert path.parent == tmp_path / "screenshots"


def test_a_folder_that_is_a_link_is_refused(tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "shots").symlink_to(tmp_path / "elsewhere")

    with pytest.raises(PermissionError, match="not owned"):
        ScreenshotFolder(tmp_path / "shots").keep(picture())

    assert list((tmp_path / "elsewhere").iterdir()) == []


def _owned_by(folder: Path, uid: int) -> Callable[[Path], os.stat_result]:
    """Return an ``lstat`` that reports ``uid`` as the owner of ``folder`` only."""
    real = Path.lstat

    def lstat(path: Path) -> os.stat_result:
        info = real(path)
        if path != folder:
            return info
        return os.stat_result((*info[:4], uid, *info[5:10]))

    return lstat


def test_a_parent_folder_root_owns_is_accepted(tmp_path: Path) -> None:
    with patch.object(Path, "lstat", _owned_by(tmp_path, 0)):
        path = ScreenshotFolder(tmp_path / "shots").keep(picture())

    assert path.parent == tmp_path / "shots"


def test_a_parent_folder_that_is_a_link_of_this_users_is_accepted(
    tmp_path: Path,
) -> None:
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "lux").symlink_to(tmp_path / "elsewhere")

    path = ScreenshotFolder(tmp_path / "lux" / "shots").keep(picture())

    assert path.is_file()


def test_a_parent_folder_another_user_owns_is_refused(tmp_path: Path) -> None:
    with (
        patch.object(Path, "lstat", _owned_by(tmp_path, os.getuid() + 1)),
        pytest.raises(PermissionError, match="owned by another user"),
    ):
        ScreenshotFolder(tmp_path / "shots").keep(picture())

    assert not (tmp_path / "shots").exists()
