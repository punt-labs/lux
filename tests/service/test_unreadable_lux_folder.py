"""A repository whose Lux folder cannot be read is reported, never a traceback."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from fastmcp import Client

from punt_lux.service.doctor_report import DoctorReport
from punt_lux.service.opencode_doctor import OpenCodeDoctor
from punt_lux.tools import mcp

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="root reads a chmod 0 folder")

_WORDS = "the repository's Lux folder cannot be read"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """An enabled checkout whose ``.punt-labs`` has no permissions."""
    root, home = tmp_path / "repo", tmp_path / "home"
    (root / ".punt-labs/lux").mkdir(parents=True)
    (root / ".punt-labs/lux/enabled").touch()
    home.mkdir()
    subprocess.run(("/usr/bin/env", "git", "init", "-q"), cwd=root, check=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(root)
    folder = root / ".punt-labs"
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        yield root
    finally:
        folder.chmod(mode)


def _lux(*args: str) -> subprocess.CompletedProcess[str]:
    command = (str(Path(sys.executable).parent / "lux"), *args)
    return subprocess.run(command, capture_output=True, text=True, check=False)


@pytest.mark.parametrize(
    "args", [("status",), ("doctor", "--host", "none")], ids=["status", "doctor"]
)
def test_a_command_reports_the_folder_and_finishes(
    repo: Path, args: tuple[str, ...]
) -> None:
    run = _lux(*args)

    assert "Traceback" not in run.stderr
    assert f"off — {_WORDS}: {repo / '.punt-labs'}" in run.stdout
    assert "Display" in run.stdout


def test_the_session_start_hook_succeeds_and_says_why(repo: Path) -> None:
    run = _lux("hook", "session-start")

    assert (run.returncode, run.stdout) == (0, "")
    assert "Traceback" not in run.stderr
    assert f"{_WORDS}: {repo / '.punt-labs'}" in run.stderr


def test_the_opencode_doctor_fails_on_the_folder(repo: Path) -> None:
    report = DoctorReport()
    with (
        patch("punt_lux.service.opencode_doctor.shutil.which", return_value="/bin/x"),
        patch.object(OpenCodeDoctor, "_probe"),
    ):
        OpenCodeDoctor(report).report()

    assert report.failed == 1
    assert f"{_WORDS}: {repo / '.punt-labs'}" in report.render()


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_the_status_tool_reports_the_folder(repo: Path) -> None:
    async with Client(mcp) as client:
        result = await client.call_tool("status", {"repo": str(repo)})

    assert f"off — {_WORDS}" in str(result.data)


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_a_tool_is_refused_and_told_what_to_restore(repo: Path) -> None:
    async with Client(mcp) as client:
        result = await client.call_tool(
            "session_identify",
            {"kind": "mcp-session", "name": "headless", "repo": str(repo)},
            raise_on_error=False,
        )

    said = str(result.content)
    assert result.is_error
    assert _WORDS in said
    assert "Restore read permission on that folder." in said
    assert "lux enable" not in said
