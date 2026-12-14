"""The sha256 of every command file a released hook copied into ~/.claude/commands.

Run ``python tests/service/legacy_command_hashes.py`` from the repository root to
print the ``LUX_LEGACY_COMMAND_HASHES`` block for ``plugin/hooks/legacy-commands.sh``.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_COMMAND_DIRS = ("plugin/commands", "commands")
_NEVER_COPIED = ("lux.md",)


class ReleasedCommands:
    """Command files as released tags carry them, which is what users installed."""

    __slots__ = ("_root",)
    _root: Path

    def __new__(cls, root: Path = ROOT) -> ReleasedCommands:
        self = super().__new__(cls)
        self._root = root
        return self

    def _git(self, *args: str) -> bytes:
        return subprocess.run(
            [shutil.which("git") or "/usr/bin/git", "-C", str(self._root), *args],
            capture_output=True,
            check=True,
        ).stdout

    def _tags(self) -> list[str]:
        tags = self._git("tag", "-l", "v*").decode().split()
        if not tags:
            msg = (
                f"no v* release tags in {self._root}: this needs a full clone "
                "with tags (CI: actions/checkout with fetch-depth: 0)"
            )
            raise LookupError(msg)
        return tags

    def _files(self, tag: str) -> list[str]:
        listing = self._git("ls-tree", "-r", "--name-only", tag, "--", *_COMMAND_DIRS)
        return [
            line
            for line in listing.decode().splitlines()
            if Path(line).name not in _NEVER_COPIED and not line.endswith("-dev.md")
        ]

    def versions(self) -> dict[tuple[str, str], bytes]:
        """Map (file name, sha256) to the bytes, one per released version."""
        found: dict[tuple[str, str], bytes] = {}
        for tag in self._tags():
            for path in self._files(tag):
                blob = self._git("cat-file", "blob", f"{tag}:{path}")
                found[(Path(path).name, hashlib.sha256(blob).hexdigest())] = blob
        return found

    def entries(self) -> list[str]:
        """Return sorted ``<sha256>  <name>`` lines, one per released version."""
        return [
            f"{digest}  {name}"
            for name, digest in sorted(self.versions(), key=lambda k: (k[0], k[1]))
        ]

    def content(self, name: str) -> bytes:
        """Return one released version of the named file."""
        for (candidate, _digest), blob in sorted(self.versions().items()):
            if candidate == name:
                return blob
        raise KeyError(name)


if __name__ == "__main__":
    for line in ReleasedCommands().entries():
        sys.stdout.write(f'  "{line}"\n')
