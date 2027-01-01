"""A restored Room database must be private before SQLite opens it."""

from pathlib import Path

import pytest

from punt_lux.hub.publications import Publications
from punt_lux.hub.room_board import RoomBoard


def _open(path: Path) -> None:
    if path.name == "publications.db":
        Publications(path.parent).live()
    else:
        with RoomBoard(path).connection():
            pass


@pytest.mark.parametrize("name", ["publications.db", "room-board.db"])
def test_restore_restricts_access_before_use(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    _open(path)
    path.chmod(0o644)
    _open(path)
    assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("name", ["publications.db", "room-board.db"])
def test_database_never_follows_a_link(tmp_path: Path, name: str) -> None:
    target = tmp_path / "unrelated"
    target.touch()
    path = tmp_path / name
    path.symlink_to(target)
    with pytest.raises(OSError):
        _open(path)
    assert target.read_bytes() == b""
