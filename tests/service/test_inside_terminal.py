"""A shell of the daemon is known by the socket file, however it is spelled."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux.service.inside_terminal import InsideTerminal


@pytest.fixture(autouse=True)
def _outside(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(InsideTerminal.MARKER, raising=False)


def test_another_name_for_the_socket_is_still_the_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    socket, other = tmp_path / "daemon.sock", tmp_path / "other-name.sock"
    socket.touch()
    other.hardlink_to(socket)
    monkeypatch.setenv(InsideTerminal.SOCKET, str(other))

    with pytest.raises(RuntimeError, match="the terminal you are typing in"):
        InsideTerminal.require_outside(socket)


def test_an_absent_socket_is_compared_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    socket = tmp_path / "daemon.sock"
    monkeypatch.setenv(InsideTerminal.SOCKET, str(tmp_path / "." / "daemon.sock"))

    with pytest.raises(RuntimeError):
        InsideTerminal.require_outside(socket)


def test_a_shell_of_another_daemon_is_outside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(InsideTerminal.SOCKET, str(tmp_path / "elsewhere.sock"))

    InsideTerminal.require_outside(tmp_path / "daemon.sock")
