"""Resolve the local process at the writer end of one accepted HTTP request."""

from __future__ import annotations

import ctypes
import os
import struct
import subprocess
import sys
from dataclasses import dataclass
from hashlib import sha256
from ipaddress import ip_address
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope


@final
@dataclass(frozen=True, slots=True)
class WriterSocket:
    """Identify a loopback connection in the client-to-Hub direction only."""

    endpoint: str

    @staticmethod
    def _endpoint(host: str, port: int) -> str:
        address = ip_address(host)
        if not address.is_loopback or not 0 < port <= 65535:
            raise ValueError("expected a local TCP endpoint")
        if address.version == 6:
            return f"[{address}]:{port}"
        return f"{address}:{port}"

    @classmethod
    def observed(cls, scope: Scope) -> Self:
        """Read the endpoints the server recorded, rejecting absent transport data."""
        if scope.provenance != "observed" or not scope.socket_pair:
            raise ValueError("missing observed socket")
        port, local, listener = scope.socket_pair
        client = cls._endpoint(scope.client_host.address, port)
        server = cls._endpoint(local, listener)
        return cls(f"{client}->{server}")

    def owner(self) -> int:
        """Require a single process holding the exact established socket."""
        # Request only process numbers and numeric loopback endpoints. No
        # caller-provided text or address is passed to the system utility.
        # lsof can exit 1 if the other family has no matching connections.
        listing = self._ipv6() if self.endpoint.startswith("[") else self._ipv4()
        return self.unique_owner(listing)

    @staticmethod
    def _ipv4() -> str:
        if sys.platform == "darwin":
            return subprocess.check_output(
                (
                    "/usr/sbin/lsof",
                    "-nP",
                    "-a",
                    "-iTCP@127.0.0.1",
                    "-sTCP:ESTABLISHED",
                    "-Fpn",
                ),
                text=True,
                timeout=2,
                stderr=subprocess.DEVNULL,
            )
        return subprocess.check_output(
            (
                "/usr/bin/lsof",
                "-nP",
                "-a",
                "-iTCP@127.0.0.1",
                "-sTCP:ESTABLISHED",
                "-Fpn",
            ),
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        )

    @staticmethod
    def _ipv6() -> str:
        if sys.platform == "darwin":
            return subprocess.check_output(
                (
                    "/usr/sbin/lsof",
                    "-nP",
                    "-a",
                    "-iTCP@[::1]",
                    "-sTCP:ESTABLISHED",
                    "-Fpn",
                ),
                text=True,
                timeout=2,
                stderr=subprocess.DEVNULL,
            )
        return subprocess.check_output(
            ("/usr/bin/lsof", "-nP", "-a", "-iTCP@[::1]", "-sTCP:ESTABLISHED", "-Fpn"),
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        )

    def unique_owner(self, listing: str) -> int:
        """Reject shared sockets, dead peers and reverse (server) entries."""
        pid = 0
        owners: set[int] = set()
        for line in listing.splitlines():
            if line.startswith("p"):
                pid = int(line[1:])
            elif line == "n" + self.endpoint and pid > 0:
                owners.add(pid)
        (owner,) = owners
        return owner


@final
class RoomWriter:
    """Give a process the same opaque attribution across requests and Hub boots."""

    __slots__ = ()

    @classmethod
    def identify(cls, scope: Scope) -> str | None:
        """Return no author when the OS cannot verify one process lifetime."""
        try:
            if scope.provenance == "in_process":
                return cls._author(os.getpid())
            socket = WriterSocket.observed(scope)
            pid = socket.owner()
            author = cls._author(pid)
            if socket.owner() == pid and cls._author(pid) == author:
                return author
        except (
            OSError,
            ValueError,
            subprocess.SubprocessError,
            AttributeError,
            ctypes.ArgumentError,
        ):
            return None
        return None

    @classmethod
    def _author(cls, pid: int) -> str:
        boot, start = cls._lifetime(pid)
        if not boot or not start:
            raise ValueError("missing process lifetime")
        return sha256(f"{boot}:{pid}:{start}".encode()).hexdigest()

    @staticmethod
    def _lifetime(pid: int) -> tuple[str, str]:
        if sys.platform == "darwin":
            boot = subprocess.check_output(
                ["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"],
                text=True,
                timeout=2,
                stderr=subprocess.DEVNULL,
            )
            return boot.strip(), RoomWriter._darwin_start(pid)
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        stat = Path(f"/proc/{pid}/stat").read_bytes().rpartition(b") ")[2].split()
        # Field 22 (starttime) follows the parenthesized command and fields 3-21.
        if len(stat) < 20 or not stat[19].isdigit():
            raise ValueError("missing process start time")
        return boot, stat[19].decode("ascii")

    @staticmethod
    def _darwin_start(pid: int) -> str:
        """Read the microsecond birth time in Darwin's proc_bsdinfo structure."""
        # <sys/proc_info.h>: PROC_PIDTBSDINFO = 3, proc_bsdinfo ends with
        # pbi_start_tvsec and pbi_start_tvusec. Refuse any other ABI size.
        info = ctypes.create_string_buffer(136)
        read = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidinfo
        read.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint64,
            ctypes.c_void_p,
            ctypes.c_int,
        ]
        read.restype = ctypes.c_int
        if read(pid, 3, 0, info, len(info)) != len(info):
            raise ValueError("missing process start time")
        seconds, micros = struct.unpack_from("=QQ", info.raw, 120)
        if not seconds or micros >= 1000000:
            raise ValueError("invalid process start time")
        return f"{seconds}.{micros:06d}"
