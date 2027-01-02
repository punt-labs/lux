"""The list of enabled checkouts follows lux enable, disable and the hook."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app

SHARED_MARKER = Path(".punt-labs/lux/enabled")
LOCAL_MARKER = Path(".punt-labs/local/lux/enabled")
IGNORED = ".punt-labs/local/\n.claude/settings.local.json\nCLAUDE.local.md\n*.lock\n"


def git(root: Path, *args: str) -> None:
    subprocess.run(
        [
            shutil.which("git") or "/usr/bin/git",
            "-C",
            str(root),
            "-c",
            "user.name=Lux Test",
            "-c",
            "user.email=lux@example.test",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        capture_output=True,
        check=True,
    )


@pytest.fixture
def home(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    path = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(path))
    return path


@pytest.fixture
def main(tmp_path: Path, home: Path) -> Path:
    root = tmp_path / "main"
    root.mkdir()
    git(root, "init", "-qb", "main")
    (root / ".gitignore").write_text(IGNORED)
    git(root, "add", ".gitignore")
    git(root, "commit", "-qm", "baseline")
    return root.resolve()


def worktree(main: Path) -> Path:
    path = main.parent / "linked"
    git(main, "worktree", "add", "-q", str(path))
    return path


def commit_marker(root: Path) -> None:
    (root / SHARED_MARKER).parent.mkdir(parents=True, exist_ok=True)
    (root / SHARED_MARKER).touch()
    git(root, "add", "-f", str(SHARED_MARKER))
    git(root, "commit", "-qm", "shared enablement")


def lux(cwd: Path, monkeypatch: pytest.MonkeyPatch, *args: str) -> str:
    monkeypatch.chdir(cwd)
    result = CliRunner().invoke(app, [*args])
    assert result.exit_code == 0, result.output
    return result.output


def listed(home: Path) -> list[str]:
    path = home / ".punt-labs/lux/checkouts.json"
    return json.loads(path.read_text()) if path.is_file() else []


def test_enable_lists_and_disable_removes_only_that_folder(
    home: Path, main: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    linked = worktree(main)
    lux(main, monkeypatch, "enable")
    lux(linked, monkeypatch, "enable")
    assert listed(home) == [str(main), str(linked)]
    lux(linked, monkeypatch, "disable")
    assert listed(home) == [str(main)]


def test_hook_lists_a_committed_marker_but_not_a_linked_worktree(
    home: Path, main: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commit_marker(main)
    linked = worktree(main)
    lux(linked, monkeypatch, "hook", "session-start")
    assert listed(home) == []
    lux(main, monkeypatch, "hook", "session-start")
    assert listed(home) == [str(main)]


def test_enable_by_hand_lists_a_worktree_holding_the_committed_marker(
    home: Path, main: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commit_marker(main)
    linked = worktree(main)
    lux(linked, monkeypatch, "enable")
    assert (linked / LOCAL_MARKER).is_file()
    assert listed(home) == [str(linked)]
    lux(linked, monkeypatch, "disable")
    assert listed(home) == []
    assert not (linked / LOCAL_MARKER).exists()


@pytest.mark.parametrize("command", ["enable", "disable"])
def test_a_list_that_cannot_be_read_is_reported_and_left_alone(
    home: Path, main: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    path = home / ".punt-labs/lux/checkouts.json"
    path.parent.mkdir(parents=True, mode=0o700)
    path.mkdir()  # reading a directory fails as any I/O error would
    output = lux(main, monkeypatch, command)
    assert "not updated" in output
    assert str(path) in output
    assert path.is_dir()
    assert (main / LOCAL_MARKER).exists() == (command == "enable")


def test_an_unwritable_list_stops_neither_enable_disable_nor_the_hook(
    home: Path,
    main: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A directory where the lock file belongs makes every write fail.
    (home / ".punt-labs/lux/checkouts.lock").mkdir(parents=True, mode=0o700)
    assert "not updated" in lux(main, monkeypatch, "enable")
    assert (main / LOCAL_MARKER).is_file()
    lux(main, monkeypatch, "hook", "session-start")
    assert "checkout list" in caplog.text
    lux(main, monkeypatch, "disable")
    assert not (main / LOCAL_MARKER).exists()
