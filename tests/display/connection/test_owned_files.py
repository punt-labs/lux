"""OwnedFiles: removes the pid file and socket only while they are still ours."""

from __future__ import annotations

import os
import socket
import tempfile
from pathlib import Path

import pytest

from punt_lux.display.connection.owned_files import OwnedFiles


def _bind(path: Path) -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(str(path))
    return sock


@pytest.fixture
def paths() -> tuple[Path, Path]:
    # Short path: AF_UNIX addresses are limited to about 104 bytes.
    root = Path(tempfile.mkdtemp(prefix="lux-"))
    return root / "d.sock", root / "d.pid"


def test_it_removes_both_files_it_owns(paths: tuple[Path, Path]) -> None:
    sock_path, pid_path = paths
    pid_path.write_text(str(os.getpid()))
    with _bind(sock_path):
        OwnedFiles(socket_path=sock_path, pid_path=pid_path).remove()
    assert (sock_path.exists(), pid_path.exists()) == (False, False)


def test_it_leaves_a_pid_file_another_process_wrote(
    paths: tuple[Path, Path],
) -> None:
    sock_path, pid_path = paths
    pid_path.write_text(str(os.getpid() + 1))
    with _bind(sock_path):
        OwnedFiles(socket_path=sock_path, pid_path=pid_path).remove()
    assert pid_path.exists()


def test_it_leaves_a_socket_a_successor_bound(paths: tuple[Path, Path]) -> None:
    sock_path, pid_path = paths
    mine = _bind(sock_path)
    owned = OwnedFiles(socket_path=sock_path, pid_path=pid_path)
    sock_path.rename(sock_path.with_name("old.sock"))
    with _bind(sock_path):
        owned.remove()
        assert sock_path.exists()
    mine.close()


def test_it_leaves_a_path_that_is_no_longer_a_socket(
    paths: tuple[Path, Path],
) -> None:
    sock_path, pid_path = paths
    with _bind(sock_path):
        owned = OwnedFiles(socket_path=sock_path, pid_path=pid_path)
        sock_path.unlink()
    sock_path.write_text("not a socket")
    owned.remove()
    assert sock_path.exists()


def test_it_survives_files_that_are_already_gone(paths: tuple[Path, Path]) -> None:
    sock_path, pid_path = paths
    with _bind(sock_path):
        owned = OwnedFiles(socket_path=sock_path, pid_path=pid_path)
        sock_path.unlink()
        owned.remove()
    assert not sock_path.exists()


def test_claiming_without_a_bound_socket_fails_loudly(
    paths: tuple[Path, Path],
) -> None:
    sock_path, pid_path = paths
    with pytest.raises(FileNotFoundError):
        OwnedFiles(socket_path=sock_path, pid_path=pid_path)
