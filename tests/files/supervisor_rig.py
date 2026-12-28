"""A stand-in for ``systemctl --user`` that really runs what the unit file names.

It keeps the real user manager out of reach: it comes first on ``PATH`` and the
session bus is unset, so no test can register or stop a real service.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Self, final

__all__ = ["SupervisorRig"]

_SYSTEMCTL = """#!{python}
import os, signal, subprocess, sys, time
from pathlib import Path

state = Path({state!r})
verb, unit = sys.argv[2], sys.argv[-1]
with (state / "calls").open("a") as log:
    log.write(" ".join(sys.argv[2:]) + "\\n")
if (state / "hung").exists() and verb == "enable":
    time.sleep(120)
if (state / "broken").exists() and verb in ("enable", "restart", "start"):
    sys.exit(1)
pid_file = state / (unit + ".pid")
unit_file = Path.home() / ".config/systemd/user" / (unit + ".service")

def pid():
    return int(pid_file.read_text()) if pid_file.exists() else 0

def is_alive(old):
    # The process can end between any two looks at it.
    try:
        return Path(f"/proc/{{old}}/stat").read_text().split(") ")[1][0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False

def stop():
    if old := pid():
        if is_alive(old):
            os.kill(old, signal.SIGTERM)
        while is_alive(old):
            time.sleep(0.02)
        pid_file.unlink()

def start():
    if pid():
        return
    line = next(x for x in unit_file.read_text().splitlines()
                if x.startswith("ExecStart="))
    command = [part.strip('"') for part in line.split("=", 1)[1].split()]
    log = (state / "daemon.log").open("ab")
    child = subprocess.Popen(command, stdout=log, stderr=log, start_new_session=True)
    pid_file.write_text(str(child.pid))

if verb == "is-active":
    print("active" if pid() else "inactive")
    sys.exit(0 if pid() else 3)
if verb == "enable" and "--now" in sys.argv:
    start()
if verb == "disable":
    stop()
if verb == "stop":
    stop()
if verb == "start":
    start()
if verb == "restart":
    stop()
    start()
"""


@final
class SupervisorRig:
    """A private home with its own supervisor and installed ``lux-files``."""

    _home: Path
    _state: Path
    __slots__ = ("_home", "_state")

    def __new__(cls, home: Path) -> Self:
        self = super().__new__(cls)
        self._home, self._state = home, home / "supervisor"
        self._state.mkdir()
        tool = self._state / "systemctl"
        tool.write_text(
            _SYSTEMCTL.format(python=sys.executable, state=str(self._state))
        )
        tool.chmod(0o700)
        (home / ".local/bin").mkdir(parents=True)
        self.install_build("first")
        return self

    def install_build(self, name: str) -> None:
        """Put a build at the installed path; it records its name when it runs."""
        binary = self._home / ".local/bin/lux-files"
        binary.write_text(
            f'#!/bin/sh\n[ "$1" = run ] && echo {name} >> '
            f'"{self._state}/builds"\nexec "{sys.executable}" -m punt_lux_files "$@"\n'
        )
        binary.chmod(0o700)

    def break_starting(self) -> None:
        (self._state / "broken").touch()

    def hang_starting(self) -> None:
        """Make the supervisor take a start request and never answer."""
        (self._state / "hung").touch()

    @property
    def environment(self) -> dict[str, str]:
        # Built from nothing: a failing test prints this, and the developer's
        # own variables hold credentials.
        env = {"HOME": str(self._home), "XDG_RUNTIME_DIR": str(self._state)}
        env["PATH"] = f"{self._state}:/usr/bin:/bin"
        env["TMPDIR"] = os.environ.get("TMPDIR", "/tmp")
        return env

    def run(self, verb: str) -> subprocess.CompletedProcess[str]:
        """Run ``lux-files <verb>`` as a person would."""
        return subprocess.run(
            [str(self._home / ".local/bin/lux-files"), verb],
            env=self.environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    @property
    def is_running(self) -> bool:
        return (self._state / "lux-files.pid").exists()

    @property
    def builds_run(self) -> list[str]:
        path = self._state / "builds"
        return path.read_text().split() if path.exists() else []

    def stop(self) -> None:
        """Stop whatever this supervisor started."""
        subprocess.run(
            [str(self._state / "systemctl"), "--user", "stop", "lux-files"],
            env=self.environment,
            check=True,
            timeout=30,
        )
