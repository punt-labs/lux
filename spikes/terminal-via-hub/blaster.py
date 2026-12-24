"""SPIKE: a synthetic upstream that sends stream frames as fast as the peer reads.

Used only for the relay-ceiling measurement: it takes luxd-pty's terminal
emulator and the shell out of the path, so the number is the relay's own.
    python blaster.py SOCKET
Each accepted connection gets 64 KiB DATA frames on channel 5 until the peer
closes; whatever the peer sends is read and discarded.
"""

from __future__ import annotations

import os
import socket
import struct
import sys
import threading

PAYLOAD = 64 * 1024
FRAME = struct.pack("<IBI", 5, 0, PAYLOAD) + b"x" * PAYLOAD


def serve(conn: socket.socket) -> None:
    def drain() -> None:
        try:
            while conn.recv(65536):
                pass
        except OSError:
            pass

    threading.Thread(target=drain, daemon=True).start()
    burst = FRAME * 16
    try:
        while True:
            conn.sendall(burst)
    except OSError:
        pass
    finally:
        conn.close()


def main() -> None:
    os.umask(0o077)
    path = sys.argv[1]
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(8)
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=serve, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    main()
