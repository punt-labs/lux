"""SessionStart installs only the bare /lux command and removes older copies."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.service.legacy_command_hashes import ReleasedCommands

PLUGIN = Path(__file__).resolve().parents[2] / "plugin"
LEGACY = Path(
    os.environ.get("LUX_LEGACY_COMMANDS_FILE", PLUGIN / "hooks/legacy-commands.sh")
)


@pytest.fixture(scope="session")
def released() -> ReleasedCommands:
    return ReleasedCommands()


@pytest.fixture(scope="session")
def released_versions(released: ReleasedCommands) -> dict[tuple[str, str], bytes]:
    return released.versions()


@pytest.fixture
def prod_plugin(tmp_path: Path) -> Path:
    """A copy of the plugin tree whose manifest names the prod plugin."""
    root = tmp_path / "plugin"
    shutil.copytree(PLUGIN, root)
    manifest = root / ".claude-plugin/plugin.json"
    manifest.write_text(manifest.read_text().replace('"lux-dev"', '"lux"'))
    return root


@pytest.fixture
def home(tmp_path: Path) -> Path:
    path = tmp_path / "home"
    (path / ".claude/commands").mkdir(parents=True)
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    git = shutil.which("git") or "/usr/bin/git"
    subprocess.run([git, "init", "-q", str(path)], check=True)
    marker = path / ".punt-labs/lux/enabled"
    marker.parent.mkdir(parents=True)
    marker.touch()
    return path


def _shipped_copy(home: Path, released: ReleasedCommands, name: str) -> Path:
    path = home / ".claude/commands" / name
    path.write_bytes(released.content(name))
    return path


def _run(
    plugin: Path,
    home: Path,
    repo: Path,
    *,
    system_path: str = "/usr/bin:/bin",
) -> subprocess.CompletedProcess[str]:
    bin_dir = home / "bin"
    bin_dir.mkdir(exist_ok=True)
    path = f"{bin_dir}:{system_path}" if system_path else str(bin_dir)
    env = {**os.environ, "HOME": str(home), "PATH": path}
    return subprocess.run(
        [str(plugin / "hooks/session-start.sh")],
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
        check=False,
        timeout=30,
    )


def _installed(home: Path) -> list[str]:
    return sorted(p.name for p in (home / ".claude/commands").iterdir())


def test_stored_hashes_match_the_release_tags(released: ReleasedCommands) -> None:
    stored = re.findall(r'^\s+"([0-9a-f]{64}  \S+)"$', LEGACY.read_text(), re.M)
    assert stored == released.entries()


def test_every_listed_name_is_a_dotted_name_or_ping(
    released_versions: dict[tuple[str, str], bytes],
) -> None:
    names = {name for name, _digest in released_versions}
    assert all(n == "ping.md" or n.count(".") == 2 for n in names)
    assert {"frame.close.md", "frame.raise.md", "ping.md"} <= names


def test_fresh_install_copies_only_lux(
    prod_plugin: Path, home: Path, repo: Path
) -> None:
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert _installed(home) == ["lux.md"]


def test_upgrade_removes_earlier_lux_copies(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    _shipped_copy(home, released, "frame.raise.md")
    _shipped_copy(home, released, "scene.ls.md")
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert _installed(home) == ["lux.md"]
    assert "removed" in result.stderr
    assert "frame.raise.md" in result.stderr
    assert "scene.ls.md" in result.stderr


def test_hyphenated_name_is_kept_even_with_shipped_content(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    hyphenated = home / ".claude/commands/scene-ls.md"
    hyphenated.write_bytes(released.content("scene.ls.md"))
    _run(prod_plugin, home, repo)
    assert hyphenated.exists()


def test_user_file_with_same_name_stays(
    prod_plugin: Path, home: Path, repo: Path
) -> None:
    mine = home / ".claude/commands/ping.md"
    mine.write_text("my own ping\n")
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert mine.read_text() == "my own ping\n"
    assert _installed(home) == ["lux.md", "ping.md"]


def test_user_file_naming_a_lux_tool_stays(
    prod_plugin: Path, home: Path, repo: Path
) -> None:
    mine = home / ".claude/commands/ping.md"
    mine.write_text("allowed-tools: mcp__plugin_lux_lux__ping\nmy own ping\n")
    _run(prod_plugin, home, repo)
    assert mine.exists()


def test_edited_copy_stays(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    path = _shipped_copy(home, released, "scene.show.md")
    path.write_bytes(path.read_bytes() + b"\nmy addition\n")
    _run(prod_plugin, home, repo)
    assert path.exists()


def test_unlisted_name_with_shipped_content_stays(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    other = home / ".claude/commands/my-custom.md"
    other.write_bytes(released.content("scene.ls.md"))
    _run(prod_plugin, home, repo)
    assert other.exists()


def test_symlink_is_not_followed(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    target = home / "elsewhere.md"
    target.write_bytes(released.content("scene.ls.md"))
    link = home / ".claude/commands/scene.ls.md"
    link.symlink_to(target)
    _run(prod_plugin, home, repo)
    assert link.is_symlink()
    assert target.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads and removes anything")
def test_unreadable_copy_is_reported_and_stays(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    path = _shipped_copy(home, released, "frame.raise.md")
    path.chmod(0o000)
    try:
        result = _run(prod_plugin, home, repo)
    finally:
        path.chmod(0o600)
    assert result.returncode == 0
    assert path.exists()
    assert "cannot read" in result.stderr
    assert "frame.raise.md" in result.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes files in a read-only dir")
def test_removal_failure_is_reported_and_never_fails_the_hook(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    path = _shipped_copy(home, released, "frame.raise.md")
    commands = home / ".claude/commands"
    shutil.copy(prod_plugin / "commands/lux.md", commands / "lux.md")
    commands.chmod(0o500)
    try:
        result = _run(prod_plugin, home, repo)
    finally:
        commands.chmod(0o700)
    assert result.returncode == 0
    assert path.exists()
    assert "cannot remove" in result.stderr
    assert "frame.raise.md" in result.stderr
    assert "Permission denied" in result.stderr


def test_a_broken_list_does_not_stop_the_hook(
    prod_plugin: Path, home: Path, repo: Path
) -> None:
    (prod_plugin / "hooks/legacy-commands.sh").write_text("if then\n")
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert "cannot load legacy-commands.sh" in result.stderr


def test_an_empty_list_is_reported_and_removes_nothing(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    (prod_plugin / "hooks/legacy-commands.sh").write_text(
        "LUX_LEGACY_COMMAND_HASHES=()\n"
    )
    path = _shipped_copy(home, released, "frame.raise.md")
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert path.exists()
    assert "no command list" in result.stderr


def test_a_missing_list_is_reported_and_removes_nothing(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    (prod_plugin / "hooks/legacy-commands.sh").unlink()
    path = _shipped_copy(home, released, "frame.raise.md")
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert path.exists()
    assert "cannot load legacy-commands.sh" in result.stderr


def test_a_directory_named_lux_md_is_reported_not_filled(
    prod_plugin: Path, home: Path, repo: Path
) -> None:
    blocker = home / ".claude/commands/lux.md"
    blocker.mkdir()
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert list(blocker.iterdir()) == []
    assert "cannot install lux.md" in result.stderr


def test_no_hash_tool_is_named_and_removes_nothing(
    prod_plugin: Path, home: Path, repo: Path, released: ReleasedCommands
) -> None:
    path = _shipped_copy(home, released, "frame.raise.md")
    bin_dir = home / "bin"
    bin_dir.mkdir()
    tools = "bash cmp cp cut dirname git grep mkdir nohup ps rm tr"
    for tool in tools.split():
        found = shutil.which(tool)
        assert found is not None, tool
        (bin_dir / tool).symlink_to(found)
    result = _run(prod_plugin, home, repo, system_path="")
    assert result.returncode == 0
    assert path.exists()
    assert "no sha256 tool" in result.stderr
    assert "cannot read" not in result.stderr


def _lux(home: Path, body: str) -> None:
    program = home / "bin/lux"
    program.parent.mkdir()
    program.write_text(f"#!/bin/sh\n{body}\n")
    program.chmod(0o755)


@pytest.mark.parametrize("dev", [False, True])
def test_a_session_lets_lux_learn_its_checkout_and_adds_no_context(
    prod_plugin: Path, home: Path, repo: Path, dev: bool
) -> None:
    _lux(home, 'echo "$PWD $*" >> "$HOME/calls"\necho context')
    result = _run(PLUGIN if dev else prod_plugin, home, repo)
    assert result.returncode == 0
    assert (home / "calls").read_text() == f"{repo} hook session-start\n"
    assert result.stdout == ""


def test_a_failing_lux_is_reported_and_never_fails_the_hook(
    prod_plugin: Path, home: Path, repo: Path
) -> None:
    _lux(home, "exit 3")
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert "lux hook session-start failed" in result.stderr


def test_a_missing_lux_is_no_error(prod_plugin: Path, home: Path, repo: Path) -> None:
    result = _run(prod_plugin, home, repo)
    assert result.returncode == 0
    assert "lux hook session-start" not in result.stderr
