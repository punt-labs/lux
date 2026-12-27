"""A real shell on a real pty, running a private tmux server."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Self

from punt_lux.pty.core import SessionCore
from punt_lux.pty.holder import PtyHolder
from punt_lux.pty.session import TerminalSession
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.wire.stream.new_request import NewRequest

# A program that asks its terminal for the background and saves the answer.
ASKER = """
import os, sys, termios, tty, select
saved = termios.tcgetattr(0)
tty.setraw(0)
os.write(1, b"\\x1b]11;?\\x07")
got = b""
while select.select([0], [], [], 1.0)[0]:
    got += os.read(0, 256)
    if got.endswith((b"\\x07", b"\\x1b\\\\")):
        break
termios.tcsetattr(0, termios.TCSADRAIN, saved)
with open(sys.argv[1], "wb") as out:
    out.write(got)
"""

# A program that bears tmux's name and is raw, but never asks for colours.
IMPOSTOR = """
import os, tty
tty.setraw(0)
os.write(1, b"IMPOSTOR READY")
while os.read(0, 1) != b"q":
    pass
"""


class RecordingHolder(PtyHolder):
    """A real pty that remembers what was written to its program."""

    _written: list[bytes]

    def __new__(cls, argv: list[str], environment: dict[str, str]) -> Self:
        self = super().__new__(cls, argv, environment=environment)
        self._written = []
        return self

    @property
    def written(self) -> list[bytes]:
        return self._written

    def write(self, data: bytes) -> None:
        self._written.append(data)
        super().write(data)


class TmuxRig:
    """One terminal session running an interactive shell that can start tmux."""

    _root: Path
    _socket: str
    _core: SessionCore
    _session: TerminalSession
    _holder: RecordingHolder

    def __new__(cls, config: str = "") -> Self:
        self = super().__new__(cls)
        self._root = Path(tempfile.mkdtemp(prefix="lxtm-", dir="/tmp"))
        self._socket = f"lux-theme-{os.getpid()}-{self._root.name}"
        (self._root / "tmux.conf").write_text(
            f'set -g default-command "/bin/sh"\n{config}\n'
        )
        (self._root / "asker.py").write_text(ASKER)
        impostor = self._root / "tmux"
        impostor.write_text(f"#!{sys.executable}\n{IMPOSTOR}")
        impostor.chmod(0o700)
        self._core = SessionCore(self._start)
        self._session = self._core.create(NewRequest(1))
        return self

    @property
    def session(self) -> TerminalSession:
        return self._session

    def type(self, text: str) -> None:
        self._session.write(text.encode())

    def command(self, line: str) -> None:
        self.type(line + "\r")

    def tmux(self, arguments: str) -> None:
        """Type a tmux command for the private server into the terminal."""
        self.command(f"tmux -L {self._socket} -f {self._root}/tmux.conf {arguments}")

    def impostor(self) -> None:
        self.command(f"{self._root}/tmux")

    def wait(self, predicate: Callable[[], bool], what: str) -> None:
        deadline = time.monotonic() + 10
        while not predicate():
            assert time.monotonic() < deadline, f"timed out waiting for {what}"
            self._core.pump()
            time.sleep(0.01)

    def settle(self, seconds: float = 0.5) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self._core.pump()
            time.sleep(0.01)

    def leader(self) -> str:
        return self._holder.foreground().name

    def wants_notices(self) -> bool:
        """Return whether the program asked to be told of theme changes."""
        self.settle()
        return self._session._screen.io.native.mode(2031)

    def wrote(self, theme: str) -> bytes:
        """Wear ``theme`` and return what that wrote to the terminal."""
        self.settle()
        before = len(self._holder.written)
        self._session.wear("light" if theme == "light" else "dark")
        written = b"".join(self._holder.written[before:])
        self.settle()
        return written

    def pane_background(self) -> bytes:
        """Ask for the background from a program in the tmux pane."""
        answer = self._root / "answer"
        answer.unlink(missing_ok=True)
        self.command(f"{sys.executable} {self._root}/asker.py {answer}")
        self.wait(lambda: answer.exists() and bool(answer.read_bytes()), "an answer")
        return answer.read_bytes()

    def close(self) -> None:
        subprocess.run(
            ["/usr/bin/env", "tmux", "-L", self._socket, "kill-server"],
            check=False,
            capture_output=True,
            env={"PATH": os.environ["PATH"], "TMUX_TMPDIR": str(self._root)},
        )
        self._core.close()
        shutil.rmtree(self._root, ignore_errors=True)

    def _start(self, _spec: SessionSpec) -> RecordingHolder:
        environment = {
            "TERM": "xterm-256color",
            "TMUX_TMPDIR": str(self._root),
            "TMUX": "",
            "ENV": "",
            "HOME": str(self._root),
        }
        self._holder = RecordingHolder(["/bin/sh", "-i"], environment)
        return self._holder
