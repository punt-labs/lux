"""The folder the program in a terminal's foreground is working in."""

from __future__ import annotations

import ctypes
import errno
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.wire.stream.folder_reply import FolderReply

if TYPE_CHECKING:
    from punt_lux.pty.foreground_program import ForegroundProgram

__all__ = ["WorkingFolder"]

# No such process: the leader has left, so its group's shell answers instead.
_GONE = frozenset({errno.ENOENT, errno.ESRCH})


@final
class WorkingFolder:
    """One process's working folder, read from the system."""

    # macOS: PROC_PIDVNODEPATHINFO, the size of its struct, and where in it the
    # current folder's path starts.
    _VNODE_PATHS: ClassVar[int] = 9
    _VNODE_SIZE: ClassVar[int] = 2352
    _PATH_AT: ClassVar[int] = 152
    _PATH_SIZE: ClassVar[int] = 1024
    # What Linux adds to the name of a folder that is no longer there.
    _DELETED: ClassVar[str] = " (deleted)"

    _pid: int
    __slots__ = ("_pid",)

    def __new__(cls, pid: int) -> Self:
        self = super().__new__(cls)
        self._pid = pid
        return self

    @classmethod
    def of(cls, foreground: ForegroundProgram, shell: int) -> FolderReply:
        """Return the folder relative paths on this terminal start from.

        Args:
            foreground: What leads the terminal's foreground group now.
            shell: The process the terminal started, asked when the leader has gone.
        """
        if foreground.is_tmux_client:
            # tmux's panes have folders of their own, which it alone knows.
            return FolderReply(problem="tmux")
        try:
            try:
                return cls(foreground.pid or shell).read()
            except OSError as error:
                if error.errno not in _GONE:
                    raise
            return cls(shell).read()
        except OSError as error:
            # A program run as another user says nothing: a guess from the
            # shell could open a different file of the same name.
            gone = error.errno in _GONE
            return FolderReply(problem="ended" if gone else "unreadable")

    def read(self) -> FolderReply:
        """Return the folder, or that it has been deleted.

        The folder itself is never looked at: on a dead network mount that
        waits, and the daemon's one thread serves every terminal. Only Linux
        says that a folder is deleted; elsewhere Files finds nothing there.

        Raises:
            OSError: The system will not say which folder the process is in.
        """
        running_on: str = sys.platform  # a str, so mypy checks both branches
        if running_on == "darwin":
            return FolderReply(self._from_libproc())
        folder = Path(f"/proc/{self._pid}/cwd").readlink().as_posix()
        if folder.endswith(self._DELETED):
            return FolderReply(problem="deleted")
        return FolderReply(folder)

    def _from_libproc(self) -> str:
        libproc = ctypes.CDLL("libproc.dylib", use_errno=True)
        buffer = ctypes.create_string_buffer(self._VNODE_SIZE)
        read = libproc.proc_pidinfo(
            self._pid,
            self._VNODE_PATHS,
            ctypes.c_uint64(0),
            buffer,
            self._VNODE_SIZE,
        )
        if read < self._VNODE_SIZE:
            raise OSError(ctypes.get_errno(), "proc_pidinfo failed")
        path = buffer.raw[self._PATH_AT : self._PATH_AT + self._PATH_SIZE]
        return os.fsdecode(path.partition(b"\0")[0])
