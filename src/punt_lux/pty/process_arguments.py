"""The argument list a running process was started with."""

from __future__ import annotations

import ctypes
import struct
import sys
from pathlib import Path
from typing import ClassVar, final

__all__ = ["ProcessArguments"]


@final
class ProcessArguments:
    """Read another process's arguments, as far as a command's name needs."""

    # A script's name comes early; a huge command line is not read whole.
    MAX_BYTES: ClassVar[int] = 4096
    # sysctl names: CTL_KERN, KERN_PROCARGS2.
    _PROCARGS2: ClassVar[tuple[int, int]] = (1, 49)

    @classmethod
    def of(cls, pid: int) -> tuple[str, ...]:
        """Return ``pid``'s arguments; none when they cannot be read."""
        try:
            # read as a str so mypy checks both branches on every host
            running_on: str = sys.platform
            if running_on == "darwin":
                return cls.from_procargs2(cls._procargs2(pid))
            with Path(f"/proc/{pid}/cmdline").open("rb") as stream:
                return cls.from_cmdline(stream.read(cls.MAX_BYTES))
        except OSError:
            # The process left, or belongs to another user: its name stands.
            return ()

    @staticmethod
    def executable(pid: int) -> str:
        """Return the path ``pid`` runs; empty where it cannot be read."""
        try:
            return str(Path(f"/proc/{pid}/exe").readlink())
        except OSError:
            return ""

    @staticmethod
    def from_cmdline(data: bytes) -> tuple[str, ...]:
        """Decode Linux's NUL-terminated argument list."""
        return tuple(
            part.decode("utf-8", "replace")
            for part in data.removesuffix(b"\0").split(b"\0")
        )

    @classmethod
    def from_procargs2(cls, data: bytes) -> tuple[str, ...]:
        """Decode macOS's count, executable path, NUL padding, then arguments."""
        if len(data) < 4:
            return ()
        (count,) = struct.unpack_from("i", data)
        _path, _, rest = data[4:].partition(b"\0")
        parts = rest.lstrip(b"\0").split(b"\0")[: max(count, 0)]
        return tuple(part.decode("utf-8", "replace") for part in parts)

    @classmethod
    def _procargs2(cls, pid: int) -> bytes:
        libc = ctypes.CDLL(None, use_errno=True)
        name = (ctypes.c_int * 3)(*cls._PROCARGS2, pid)
        size = ctypes.c_size_t(0)
        if libc.sysctl(name, 3, None, ctypes.byref(size), None, 0):
            raise OSError(ctypes.get_errno(), "sysctl KERN_PROCARGS2 failed")
        buffer = ctypes.create_string_buffer(size.value)
        if libc.sysctl(name, 3, buffer, ctypes.byref(size), None, 0):
            raise OSError(ctypes.get_errno(), "sysctl KERN_PROCARGS2 failed")
        return buffer.raw[: size.value]
