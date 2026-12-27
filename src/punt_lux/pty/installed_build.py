"""The ``luxd-pty`` on disk, which may be newer than the code that is running."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Self, final


@final
@dataclass(frozen=True, slots=True)
class InstalledBuild:
    """The command line that starts this daemon again from the files installed."""

    command: tuple[str, ...]  # the program and the options this daemon took

    @classmethod
    def running(cls, socket: Path, *, menu: bool) -> Self:
        """Return the build this process was started from, with its options."""
        script = Path(sys.argv[0])
        # The supervisor starts a script; a source tree is started as a module.
        if script.is_file() and os.access(script, os.X_OK):
            program: tuple[str, ...] = (str(script.absolute()),)
        else:
            program = (sys.executable, "-m", "punt_lux.pty")
        options = () if menu else ("--no-menu",)
        return cls((*program, "--socket", str(socket), *options))

    def argv(self, option: str, record: int) -> list[str]:
        """Return the command that gives the build ``record`` under ``option``."""
        return [*self.command, option, str(record)]
