"""With a real shell on a real pty, a terminal takes its program's name."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from collections.abc import Iterator

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.holder import PtyHolder
from punt_lux.wire.stream.new_request import NewRequest

_SHELL = ["/bin/bash", "--norc", "--noprofile", "-i"]
# The follower's delays pass ten times sooner than a user would see them.
_SPEED = 10.0


class _Shell:
    """One daemon session running bash, watched for its names."""

    def __init__(self) -> None:
        self.core = SessionCore(
            lambda _spec: PtyHolder(_SHELL), clock=lambda: time.monotonic() * _SPEED
        )
        self.name = self.core.create(NewRequest(1)).name
        self.names: list[str] = []

    def type(self, line: str) -> None:
        self.core.write(self.name, line.encode())

    def watch(self, seconds: float, until: str = "") -> str:
        """Run the daemon's loop; record each new name and return the last."""
        deadline = time.monotonic() + seconds
        label = self.core.get(self.name).label
        while time.monotonic() < deadline and label != until:
            self.core.pump()
            if self.core.renames():
                label = self.core.get(self.name).label
                self.names.append(label)
            time.sleep(0.01)
        return label


@pytest.fixture
def shell() -> Iterator[_Shell]:
    started = _Shell()
    try:
        started.watch(0.5)
        yield started
    finally:
        started.core.close()


def test_a_program_names_the_terminal_and_gives_the_number_back(shell: _Shell) -> None:
    shell.type("sleep 30\n")
    assert shell.watch(8.0, until="sleep") == "sleep"
    shell.type("\x03")
    assert shell.watch(8.0, until="Terminal 1") == "Terminal 1"


def test_a_quick_command_changes_nothing(shell: _Shell) -> None:
    shell.type("ls /\n")
    shell.watch(1.0)
    assert shell.names == []


def test_a_title_the_program_sets_names_the_terminal(shell: _Shell) -> None:
    title = r"\033]0;Nightly build\007"
    code = f"import time; print('{title}', end='', flush=True); time.sleep(30)"
    shell.type(f'python3 -c "{code}"\n')
    assert shell.watch(8.0, until="Nightly build") == "Nightly build"


_TMUX = shutil.which("tmux") or ""


@pytest.mark.skipif(not _TMUX, reason="needs tmux")
def test_a_private_tmux_server_names_the_terminal_tmux(shell: _Shell) -> None:
    socket = f"lux-test-{os.getpid()}"
    shell.type(f"tmux -L {socket} -f /dev/null new-session\n")
    try:
        assert shell.watch(8.0, until="tmux") == "tmux"
    finally:
        # Only the server this test started: the socket name is its own.
        subprocess.run([_TMUX, "-L", socket, "kill-server"], check=False)
