"""ReleasedCommands counts only releases whose hook copied every command."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

from tests.service.legacy_command_hashes import ReleasedCommands

_GIT = shutil.which("git") or "/usr/bin/git"
# The throwaway repo must not depend on the developer's identity or signing setup.
_ISOLATED = (
    *("-c", "user.name=t", "-c", "user.email=t@t"),
    *("-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"),
)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        [_GIT, "-C", str(repo), *_ISOLATED, *args],
        check=True,
        capture_output=True,
    )


def _tag(repo: Path, tag: str, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", tag)
    _git(repo, "tag", tag)


def _line(name: str, text: str) -> str:
    return f"{hashlib.sha256(text.encode()).hexdigest()}  {name}"


def test_a_release_that_ships_the_hash_list_contributes_nothing(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _tag(
        repo,
        "v0.1.0",
        {
            "plugin/commands/scene.ls.md": "old scene ls\n",
            "plugin/commands/ping.md": "old ping\n",
            "plugin/commands/lux.md": "lux\n",
        },
    )
    (repo / "plugin/commands/scene.ls.md").unlink()
    _tag(
        repo,
        "v0.2.0",
        {
            "plugin/commands/scene-ls.md": "new scene ls\n",
            "plugin/commands/ping.md": "new ping\n",
            "plugin/hooks/legacy-commands.sh": "LUX_LEGACY_COMMAND_HASHES=()\n",
        },
    )
    assert ReleasedCommands(repo).entries() == [
        _line("ping.md", "old ping\n"),
        _line("scene.ls.md", "old scene ls\n"),
    ]
