"""A launcher whose program fails keeps its session and its screen."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.holder import PtyHolder
from punt_lux.pty.launcher_catalogue import LauncherCatalogue
from punt_lux.pty.launcher_file import LauncherFile
from punt_lux.pty.process_port import ProcessPort
from punt_lux.pty.session import TerminalSession
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.terminal.snapshot import restore_binary
from punt_lux.wire.stream.new_request import NewRequest

pytestmark = pytest.mark.integration


def _shell(spec: SessionSpec) -> ProcessPort:
    """Run the launcher's command in a bare shell that reads no startup files."""
    argv = ["/bin/bash", "--norc", "--noprofile", "-c", spec.launcher.command]
    return PtyHolder(argv, cols=spec.cols, rows=spec.rows)


def _start(tmp_path: Path, command: str) -> tuple[SessionCore, TerminalSession]:
    path = tmp_path / "terminals.toml"
    path.write_text(f'[[launcher]]\nname = "Tool"\ncommand = "{command}"\n')
    core = SessionCore(_shell, catalogue=LauncherCatalogue(LauncherFile(path)))
    return core, core.create(NewRequest(1, "", launcher="Tool"))


def _run_to_end(core: SessionCore, session: TerminalSession) -> str:
    """Pump until the session stops running, then return its screen."""
    deadline = time.monotonic() + 8
    while session.describe()["state"] == "running":
        assert time.monotonic() < deadline, "the program never ended"
        core.pump()
        time.sleep(0.005)
    return restore_binary(session.capture().data).text()


def _start_shell(tmp_path: Path, cwd: str) -> tuple[SessionCore, TerminalSession]:
    """Start a launcher that names a directory and no command: a login shell."""
    path = tmp_path / "terminals.toml"
    path.write_text(f'[[launcher]]\nname = "Work"\ncwd = "{cwd}"\n')
    core = SessionCore(catalogue=LauncherCatalogue(LauncherFile(path)))
    return core, core.create(NewRequest(1, "", launcher="Work"))


def test_a_shell_whose_directory_is_missing_is_held_and_says_so(
    tmp_path: Path,
) -> None:
    core, session = _start_shell(tmp_path, str(tmp_path / "gone"))
    try:
        screen = _run_to_end(core, session)

        assert "cannot start in" in screen
        assert "[process exited: status 127]" in screen
        assert session.describe()["state"] == "held"
    finally:
        core.close()


def test_a_shell_that_started_is_not_held_when_it_exits_127(tmp_path: Path) -> None:
    core, session = _start_shell(tmp_path, str(tmp_path))
    try:
        session.write(b"exit 127\n")
        _run_to_end(core, session)

        assert session.describe()["state"] == "exited"
    finally:
        core.close()


def test_a_mistyped_command_is_held_with_the_shells_message_and_status(
    tmp_path: Path,
) -> None:
    core, session = _start(tmp_path, "lazzygit-not-installed")
    try:
        screen = _run_to_end(core, session)

        assert "lazzygit-not-installed: command not found" in screen
        assert "[process exited: status 127]" in screen
        assert session.describe()["state"] == "held"
        assert not session.finished
    finally:
        core.close()
