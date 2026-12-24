"""A launcher's program runs in its directory, on the user's own PATH."""

from __future__ import annotations

import os
import pwd
import time
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.launcher import Launcher
from punt_lux.pty.process_factory import ProcessFactory
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.wire.stream.new_request import NewRequest

pytestmark = pytest.mark.integration


@pytest.fixture
def account(tmp_path: Path) -> Iterator[Path]:
    """A home whose PATH entry is added by an interactive-only startup file."""
    real = pwd.getpwuid(os.getuid())
    (tmp_path / "bin").mkdir()
    program = tmp_path / "bin" / "lux-only-here"
    program.write_text('#!/bin/sh\necho "FOUND in $(pwd)"\n')
    program.chmod(0o700)
    (tmp_path / ".bash_profile").write_text('. "$HOME/.bashrc"\n')
    (tmp_path / ".bashrc").write_text(
        'case $- in *i*) ;; *) return ;; esac\nPATH="$HOME/bin:$PATH"\n'
    )
    entry = pwd.struct_passwd(
        (real.pw_name, "x", real.pw_uid, real.pw_gid, "", str(tmp_path), "/bin/bash")
    )
    with patch("punt_lux.pty.environment.pwd.getpwuid", return_value=entry):
        yield tmp_path


def run(launcher: Launcher) -> tuple[str, int]:
    """Return what the launcher printed and how it exited."""
    spec = SessionSpec(
        "t0.1", "x", NewRequest(1, launcher=launcher.name, cols=200), launcher
    )
    process = ProcessFactory.start(spec)
    output = bytearray()
    deadline = time.monotonic() + 5
    while (process.alive or process.exit_code is None) and time.monotonic() < deadline:
        output += process.pump()
        time.sleep(0.01)
    while not process.close():  # until the process group is reaped
        time.sleep(0.01)
    code = process.exit_code
    assert code is not None
    return output.decode(errors="replace"), code


def test_a_program_on_path_only_through_a_startup_file_runs(account: Path) -> None:
    output, code = run(Launcher("only", "lux-only-here"))
    assert (f"FOUND in {account}" in output, code) == (True, 0)


def test_the_program_starts_in_the_listed_directory(account: Path) -> None:
    (account / "work").mkdir()
    output, _code = run(Launcher("only", "lux-only-here", "~/work"))
    assert f"FOUND in {account / 'work'}" in output


def test_a_missing_directory_stops_the_command(account: Path) -> None:
    output, code = run(Launcher("only", "lux-only-here", "~/absent"))
    assert f"cannot start in {account / 'absent'}" in output
    assert ("FOUND" in output, code) == (False, 127)
