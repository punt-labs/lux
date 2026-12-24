"""terminals.toml: each broken-file case, and the once-a-second look."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from punt_lux.pty.launcher import Launcher
from punt_lux.pty.launcher_catalogue import LauncherCatalogue
from punt_lux.pty.launcher_file import LauncherFile
from punt_lux.pty.session_refusal import SessionNotFoundError

GOOD = '[[launcher]]\nname = "claude"\ncommand = "claude"\ncwd = "~/Coding"\n'
HTOP = '[[launcher]]\nname = "htop"\ncommand = "htop"\n'


class Clock:
    """A clock a test moves by hand."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Listed:
    """A catalogue over one file in a temporary directory."""

    def __init__(self, directory: Path, text: str = GOOD) -> None:
        self.path = directory / "terminals.toml"
        self.path.write_text(text)
        self.clock = Clock()
        self.catalogue = LauncherCatalogue(LauncherFile(self.path), self.clock)

    def names(self) -> list[str]:
        return [entry.name for entry in self.catalogue.listing()]


def _not_toml(path: Path) -> None:
    path.write_text("[[launcher]\n")


def _not_an_array(path: Path) -> None:
    path.write_text('[launcher]\nname = "x"\n')


def _unreadable(path: Path) -> None:
    path.chmod(0)


def _world_writable(path: Path) -> None:
    path.chmod(0o666)


def _a_fifo(path: Path) -> None:
    path.unlink()
    os.mkfifo(path)


@pytest.mark.parametrize(
    "damage", [_not_toml, _not_an_array, _unreadable, _world_writable, _a_fifo]
)
def test_a_broken_file_keeps_the_last_good_entries(
    tmp_path: Path, damage: Callable[[Path], None], caplog: pytest.LogCaptureFixture
) -> None:
    listed = Listed(tmp_path)
    damage(listed.path)
    assert listed.names() == ["claude"]
    assert listed.names() == ["claude"]
    (record,) = caplog.records  # once per file version
    assert record.levelno == logging.WARNING


def test_a_file_owned_by_another_user_is_refused(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.write_text(HTOP)
    with patch("punt_lux.pty.launcher_file.os.getuid", return_value=os.getuid() + 1):
        assert listed.names() == ["claude"]


def test_a_group_writable_file_is_accepted(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.write_text(HTOP)
    listed.path.chmod(0o664)
    assert listed.names() == ["htop"]


def test_a_broken_file_at_start_lists_the_shell_alone(tmp_path: Path) -> None:
    listed = Listed(tmp_path, "nonsense =")
    assert listed.names() == []
    assert listed.catalogue.resolve("") == Launcher.SHELL


def test_a_repaired_file_loads(tmp_path: Path) -> None:
    listed = Listed(tmp_path, "nonsense =")
    listed.path.write_text(HTOP)
    assert listed.names() == ["htop"]


def test_a_deleted_file_empties_the_list(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.unlink()
    assert listed.names() == []


@pytest.mark.parametrize(
    "entry",
    [
        'name = "bad"\ncomand = "x"',
        'name = "New terminal"',
        'name = ""',
        'command = "x"',
        f'name = "{"n" * 60}"',
        'name = "claude"\ncommand = "other"',
        'name = "bad"\ncommand = 3',
        'name = "bad"\ncwd = ["x"]',
        'name = "bad\\u001f"',
        'name = "bad"\ncommand = "a\\u0000b"',
        'name = "bad"\nhosts = ["pembroke"]',
    ],
)
def test_one_bad_entry_is_skipped_alone(
    tmp_path: Path, entry: str, caplog: pytest.LogCaptureFixture
) -> None:
    listed = Listed(tmp_path, f"{GOOD}[[launcher]]\n{entry}\n{HTOP}")
    assert listed.names() == ["claude", "htop"]
    assert "launcher 2" in caplog.text


def test_the_gate_key_is_not_a_problem(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    listed = Listed(tmp_path, f"allow_runtime_launchers = true\n{HTOP}")
    assert listed.names() == ["htop"]
    assert not caplog.records


def test_the_loop_looks_at_most_once_a_second(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    file = LauncherFile(listed.path)
    with patch.object(file, "read", wraps=file.read) as read:
        catalogue = LauncherCatalogue(file, listed.clock)
        for _ in range(100):
            listed.clock.now += 0.005
            catalogue.refresh()
        assert read.call_count == 1
        listed.clock.now += 1.0
        catalogue.refresh()
        assert read.call_count == 2


def test_resolving_looks_at_once(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.write_text(HTOP)
    assert listed.catalogue.resolve("htop").command == "htop"
    with pytest.raises(SessionNotFoundError, match="unknown launcher 'claude'"):
        listed.catalogue.resolve("claude")


@pytest.mark.parametrize(
    ("cwd", "expected"),
    [
        ("", ""),
        ("~", "/home/u"),
        ("~/Coding", "/home/u/Coding"),
        ("/srv", "/srv"),
        ("src", "/home/u/src"),
    ],
)
def test_the_directory_is_taken_from_the_users_home(cwd: str, expected: str) -> None:
    assert Launcher("x", "x", cwd).directory("/home/u") == expected
