"""ForegroundProgram -- what leads a pty's foreground process group right now."""

from __future__ import annotations

import ctypes
import errno
import logging
import os
import sys
import termios
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self

from punt_lux.kernel.first_report import FirstReport
from punt_lux.pty.invocation import Invocation
from punt_lux.pty.process_arguments import ProcessArguments

__all__ = ["ForegroundProgram"]

logger = logging.getLogger(__name__)
_first = FirstReport(logger)
# The leader exited, or the pty closed, while being read.
_EXPECTED = frozenset({errno.ENOENT, errno.ESRCH, errno.EBADF, errno.EIO})


@dataclass(frozen=True, slots=True)
class ForegroundProgram:
    """The id, name and terminal mode of a pty's foreground leader."""

    pid: int
    name: str
    is_raw: bool  # canonical input and echo are both off
    arguments: tuple[str, ...] = ()  # read where a script may run

    SHELL_NAMES: ClassVar[frozenset[str]] = frozenset(
        {"bash", "zsh", "fish", "sh", "dash"}
    )

    # Linux names a tmux client by its process title, macOS by its executable.
    TMUX_NAMES: ClassVar[frozenset[str]] = frozenset({"tmux: client", "tmux"})

    @property
    def is_tmux_client(self) -> bool:
        """Whether an attached tmux is reading the terminal.

        Commands such as ``tmux wait-for`` bear the name but leave the terminal
        in canonical mode.
        """
        return self.is_raw and self.name in self.TMUX_NAMES

    @property
    def is_shell(self) -> bool:
        """Whether the leader is itself a shell, and so no program to name."""
        return self.name in self.SHELL_NAMES

    @property
    def command(self) -> str:
        """What the program is called, a script rather than its interpreter."""
        return Invocation(self.name, self.arguments).command

    @classmethod
    def none(cls) -> Self:
        """Return the leader of a terminal that has none."""
        return cls(0, "", is_raw=False)

    @classmethod
    def of(cls, master: int) -> Self:
        """Return the foreground leader of the pty whose master is ``master``."""
        try:
            pid = os.tcgetpgrp(master)
            flags = termios.tcgetattr(master)[3]
            name, arguments = cls._identity(pid)
            # A leader that changed meanwhile would pair one program's id with
            # another's terminal mode.
            if os.tcgetpgrp(master) != pid:
                return cls.none()
        except (OSError, termios.error) as error:
            number = error.errno if isinstance(error, OSError) else error.args[0]
            if number not in _EXPECTED:
                _first.report(
                    number, "cannot read a terminal's foreground program: %s", error
                )
            return cls.none()
        is_raw = not flags & (termios.ICANON | termios.ECHO)
        return cls(pid, name, is_raw, arguments)

    @classmethod
    def _identity(cls, pid: int) -> tuple[str, tuple[str, ...]]:
        """Return ``pid``'s name and, where a script may run, its arguments."""
        name = cls._name_of(pid)
        if not Invocation(name, ()).may_run_script:
            return name, ()
        arguments = ProcessArguments.of(pid)
        executable = ProcessArguments.executable(pid)
        return Invocation(name, arguments).runtime(executable), arguments

    @staticmethod
    def _name_of(pid: int) -> str:
        # read as a str so mypy checks both branches on every host
        running_on: str = sys.platform
        if running_on == "darwin":
            buffer = ctypes.create_string_buffer(256)
            libproc = ctypes.CDLL("libproc.dylib", use_errno=True)
            if libproc.proc_name(pid, buffer, len(buffer)) <= 0:
                raise OSError(ctypes.get_errno(), "proc_name failed")
            return buffer.value.decode("utf-8", "replace")
        return Path(f"/proc/{pid}/comm").read_text(errors="replace").rstrip("\n")
