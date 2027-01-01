"""A restored Room database must be private before SQLite opens it."""

import sqlite3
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
def test_shared_writable_parent_cannot_host_a_database(
    tmp_path: Path, name: str
) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o770)
    path = shared / name
    with pytest.raises(PermissionError):
        _open(path)
    assert not path.exists()


@pytest.mark.parametrize("name", ["publications.db", "room-board.db"])
def test_database_never_follows_a_link(tmp_path: Path, name: str) -> None:
    target = tmp_path / "unrelated"
    target.touch()
    path = tmp_path / name
    path.symlink_to(target)
    with pytest.raises(OSError):
        _open(path)
    assert target.read_bytes() == b""


@pytest.mark.parametrize("name", ["publications.db", "room-board.db"])
@pytest.mark.parametrize("restore", [False, True])
def test_swapped_database_is_rejected_before_schema_writes(
    tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch, *, restore: bool
) -> None:
    path = tmp_path / name
    original = tmp_path / "original"
    target = tmp_path / "unrelated"
    target.touch(mode=0o600)
    connect = sqlite3.connect

    def swapped(database: str | Path, *, uri: bool = False) -> sqlite3.Connection:
        path.rename(original)
        path.symlink_to(target)
        try:
            return connect(database, uri=uri)
        finally:
            if restore:
                original.replace(path)

    monkeypatch.setattr(sqlite3, "connect", swapped)
    with pytest.raises(OSError):
        _open(path)
    assert target.read_bytes() == b""
