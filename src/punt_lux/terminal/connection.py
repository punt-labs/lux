"""Nonblocking, authenticated local transport for a terminal viewer."""

from __future__ import annotations

import errno
import select
import selectors
import socket
import ssl
import time
from pathlib import Path
from typing import Self

from punt_lux.kernel.credentials import PeerCredentials
from punt_lux.kernel.socket_writer import SocketWriter
from punt_lux.kernel.tls_residue import TLS_CALL
from punt_lux.wire.stream.frames import MAX_READ_BYTES, Frame, FrameDecoder


class TerminalConnection:
    _socket: socket.socket
    _decoder: FrameDecoder
    _writer: SocketWriter
    _connected: bool
    _closed: bool

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._socket.settimeout(0.0)
        self._decoder = FrameDecoder()
        self._writer = SocketWriter(limit=2 * 1024 * 1024)
        self._connected = False
        self._closed = False
        code = self._socket.connect_ex(str(path))
        if code not in (0, errno.EINPROGRESS, errno.EAGAIN, errno.EWOULDBLOCK):
            self.close()
            raise OSError(code, "terminal socket unavailable")
        return self

    @classmethod
    def adopt(cls, sock: socket.socket) -> Self:
        """Carry frames over ``sock``, a connection already open and admitted."""
        self = super().__new__(cls)
        sock.settimeout(0.0)
        self._socket = sock
        self._decoder = FrameDecoder()
        self._writer = SocketWriter(limit=2 * 1024 * 1024)
        self._connected, self._closed = True, False
        return self

    @property
    def has_buffered(self) -> bool:
        """Whether TLS holds decrypted bytes that no selector will report."""
        return (
            not self._closed
            and isinstance(self._socket, ssl.SSLSocket)
            and self._socket.pending() > 0
        )

    def watch(self, sel: selectors.BaseSelector) -> None:
        """Register the socket with ``sel``.

        It is watched for reading, and for writing while it is still connecting or
        holds unsent bytes.
        """
        events = selectors.EVENT_READ
        if not self._connected or self._writer.pending_bytes:
            events |= selectors.EVENT_WRITE
        sel.register(self._socket, events, self._socket)

    def queue(self, frame: Frame) -> None:
        if self._closed:
            raise ConnectionError("terminal connection is closed")
        self._writer.append(frame.encode())

    def pump(self, budget_s: float = 0.003) -> list[Frame]:
        if self._closed:
            return []
        if not self._connect_ready():
            return []
        self._flush()
        frames: list[Frame] = []
        deadline = time.monotonic() + budget_s
        received = 0
        while time.monotonic() < deadline and received < 256 * 1024:
            try:
                data = self._receive()
            except (BlockingIOError, ssl.SSLWantReadError):
                break
            received += len(data)
            frames.extend(self._decoder.feed(data))
        return frames

    def drain(self, timeout_s: float) -> None:
        """Send queued frames until none remain or ``timeout_s`` passes.

        Called before a deliberate close so input the user already typed still
        reaches the program. A peer that stops reading cannot hold the Display:
        the wait is bounded, and an error ends it.
        """
        if self._closed:
            return
        deadline = time.monotonic() + timeout_s
        try:
            while self._writer.pending_bytes and time.monotonic() < deadline:
                if not self._connect_ready():
                    select.select([], [self._socket], [], 0.01)
                    continue
                self._flush()
                if self._writer.pending_bytes:
                    select.select([], [self._socket], [], 0.01)
        except (OSError, ConnectionError):
            return

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._socket.close()
            self._writer.clear()

    def _flush(self) -> None:
        try:
            with TLS_CALL:
                self._writer.flush(self._socket)
        except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
            return  # TLS needs another event first; a later pass retries

    def _receive(self) -> bytes:
        with TLS_CALL:
            data = self._socket.recv(MAX_READ_BYTES)
        if not data:
            self._decoder.finish()
            raise EOFError("terminal stream disconnected")
        return data

    def _connect_ready(self) -> bool:
        if self._connected:
            return True
        if not select.select([], [self._socket], [], 0)[1]:
            return False
        code = self._socket.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if code:
            raise OSError(code, "terminal socket connection failed")
        PeerCredentials.require_same_user(self._socket)
        self._connected = True
        return True
