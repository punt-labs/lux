"""A throwaway git repository for the Files tests."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

GIT = shutil.which("git") or "git"

type Write = Callable[[str, str | bytes], Path]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run([GIT, "init", "-q", str(root)], check=True)
    return root


@pytest.fixture
def write(repo: Path) -> Write:
    def _write(name: str, content: str | bytes) -> Path:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode() if isinstance(content, str) else content
        path.write_bytes(data)
        return path

    return _write
