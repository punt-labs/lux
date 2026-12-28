"""Name a process that forks in ``ps``, ``top`` and ``pgrep``."""

from __future__ import annotations

import ctypes
import sys
from typing import final

from punt_lux.service.proctitle import set_process_title

__all__ = ["ForkSafeTitle"]


@final
class ForkSafeTitle:
    """Set a title without starting a thread.

    On macOS ``setproctitle`` starts LaunchServices threads, and a fork of a
    process with threads can deadlock. There the title is written over the
    process's own arguments, which is what ``ps`` and ``pgrep`` read.
    """

    __slots__ = ()

    @staticmethod
    def show(name: str) -> None:
        """Show ``name`` as this process's title."""
        if sys.platform == "darwin":
            ForkSafeTitle._write_over_arguments(name.encode())
        else:
            set_process_title(name)

    @staticmethod
    def _write_over_arguments(title: bytes) -> None:
        """Put ``title`` where the arguments are; Python has its own copy of them."""
        system = ctypes.CDLL(None)
        system._NSGetArgc.restype = ctypes.POINTER(ctypes.c_int)
        system._NSGetArgv.restype = ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
        count = system._NSGetArgc().contents.value
        arguments = system._NSGetArgv().contents
        start, last = arguments[0], arguments[count - 1]
        room = last + len(ctypes.string_at(last)) - start
        ctypes.memmove(start, title[:room].ljust(room, b"\0"), room)
