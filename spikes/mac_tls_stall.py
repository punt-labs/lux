"""Measure the longest pause in a TLS write to a slow reader, and whether it ends."""

from __future__ import annotations

import select
import socket
import ssl
import sys
import tempfile
import threading
import time
from pathlib import Path

from tests.display._mtls_harness import MtlsMaterial
from tests.kernel.test_tls_residue import TlsLinks

_BYTES = 2 * 1024 * 1024
_GIVE_UP = 31.0
_RUNS = 5


def _local_pair(scratch: Path) -> tuple[ssl.SSLSocket, ssl.SSLSocket]:
    material = MtlsMaterial(scratch)
    near, far = socket.socketpair()
    served: list[ssl.SSLSocket] = []
    server = material.server_context()
    thread = threading.Thread(
        target=lambda: served.append(server.wrap_socket(far, server_side=True))
    )
    thread.start()
    mine = material.trusted_client_context("hub.example.com").wrap_socket(near)
    thread.join()
    mine.settimeout(0.0)
    return mine, served[0]


def _measure(
    mine: ssl.SSLSocket, peer: ssl.SSLSocket, piece: int
) -> tuple[bool, float, float]:
    """Return whether all of it arrived, the longest pause, and the time taken."""
    got = [0]

    def read() -> None:
        while got[0] < _BYTES and (chunk := peer.recv(16384)):
            got[0] += len(chunk)
            time.sleep(0.01)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    data = memoryview(b"x" * _BYTES)
    began = moved = time.monotonic()
    longest, at = 0.0, 0
    while at < _BYTES and time.monotonic() - moved < _GIVE_UP:
        try:
            sent = mine.send(data[at : at + piece])
        except ssl.SSLWantWriteError:
            select.select([], [mine], [], 0.05)
            continue
        except ssl.SSLWantReadError:
            select.select([mine], [], [], 0.05)
            continue
        now = time.monotonic()
        longest, moved, at = max(longest, now - moved), now, at + sent
    reader.join(_GIVE_UP if at == _BYTES else 0.1)
    return got[0] == _BYTES, longest, time.monotonic() - began


def _case(kind: str, *, narrow: bool) -> bool:
    ok = True
    for run in range(_RUNS):
        scratch = Path(tempfile.mkdtemp(prefix="lux-"))
        pair = _local_pair(scratch) if kind == "local" else TlsLinks(scratch).pair()
        mine, peer = pair
        if narrow:
            mine.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
            if kind == "network":
                peer.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
        arrived, longest, took = _measure(mine, peer, 16384)
        ok = ok and arrived
        sys.stdout.write(
            f"{sys.platform} {kind:8} narrow={narrow!s:5} run={run} "
            f"arrived={arrived} longest_pause={longest:.3f}s took={took:.2f}s\n"
        )
        sys.stdout.flush()
    return ok


if __name__ == "__main__":
    results = [
        _case(kind, narrow=narrow)
        for kind, narrow in (("network", True), ("network", False), ("local", True))
    ]
    sys.exit(0 if all(results) else 1)
