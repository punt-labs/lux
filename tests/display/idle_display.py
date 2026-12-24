"""A Display whose render thread paints once a second, and a probe that dials it."""

from __future__ import annotations

import json
import math
import select
import socket
import struct
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Self

from punt_lux.display import RenderLoop
from punt_lux.display.connection import WakeGate
from punt_lux.display.connection.connection_thread import ConnectionThread
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.connection.socket_binder import SocketBinder
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.handoff import Handoff
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model.frame_header import HEADER_FORMAT, HEADER_SIZE
from punt_lux.wire.model.framing import encode_frame
from punt_lux.wire.model.messages import Message, message_to_dict

FRAME_PERIOD_SECONDS = 1.0
PROBE_TIMEOUT_SECONDS = 2.5


class IdleDisplay:
    """A real connection thread and ``RenderLoop`` on a bound socket, idling.

    ``hello_imgui`` idles a hidden or unchanging window to about one frame a
    second.  The driver imitates that without a window: it takes the render
    thread's per-frame turn once, then once every ``FRAME_PERIOD_SECONDS``.  The
    wake gate stays closed, as it is before the window exists, so only the
    connection thread can answer a dial between frames.
    """

    _loop: RenderLoop
    _directory: Path
    _thread: ConnectionThread
    _listener: socket.socket | None
    _stop: threading.Event
    _driver: threading.Thread

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._directory = Path(tempfile.mkdtemp(prefix="lux-"))
        log = DisplayLog()
        self._listener = None
        self._thread = ConnectionThread(
            listener=self._bind(),
            handler=PeerHandler.standard(log),
            wake=WakeGate(),
            record_error=log.record_error,
        )
        self._loop = RenderLoop(
            str(self._directory / "d.sock"),
            handoff=Handoff(self._thread.inbox, self._thread.outbox, log),
        )
        self._stop = threading.Event()
        self._driver = threading.Thread(target=self._drive, daemon=True)
        return self

    @property
    def socket_path(self) -> Path:
        """Return the path the Display listens on."""
        return self._directory / "d.sock"

    def start(self) -> None:
        """Start serving the socket and painting once a second."""
        self._thread.start()
        self._driver.start()

    def stop(self) -> None:
        """Stop the driver and the connection thread, closing every socket."""
        self._stop.set()
        self._driver.join(timeout=3.0)
        self._thread.stop()
        if self._listener is not None:
            self._listener.close()

    def _bind(self) -> socket.socket:
        listener = SocketBinder(DisplayPaths(self.socket_path)).bind()
        assert listener is not None
        self._listener = listener
        return listener

    def _drive(self) -> None:
        while True:
            self._loop._intake.begin_frame()
            self._loop._outbox.flush()
            if self._stop.wait(FRAME_PERIOD_SECONDS):
                return


class Probe:
    """A client that dials the Display and times each frame it gets back."""

    _sock: socket.socket
    _dialled_at: float
    _buffer: bytearray

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.connect(str(path))
        self._dialled_at = time.monotonic()
        self._buffer = bytearray()
        return self

    def send(self, msg: Message, seq: int) -> None:
        """Send one numbered frame, as the Hub's dial writer does."""
        self._sock.sendall(encode_frame({**message_to_dict(msg), "seq": seq}))
        self._dialled_at = time.monotonic()

    def await_frame(self, kind: str) -> float:
        """Return seconds until a frame of ``kind`` arrives, or infinity."""
        started = time.monotonic()
        deadline = started + PROBE_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            frame = self._next_frame(deadline)
            if frame is not None and frame.get("type") == kind:
                return time.monotonic() - started
        return math.inf

    def close(self) -> None:
        """Close the dial."""
        self._sock.close()

    def _next_frame(self, deadline: float) -> dict[str, Any] | None:
        while True:
            if len(self._buffer) >= HEADER_SIZE:
                (length,) = struct.unpack(HEADER_FORMAT, self._buffer[:HEADER_SIZE])
                if len(self._buffer) >= HEADER_SIZE + length:
                    body = bytes(self._buffer[HEADER_SIZE : HEADER_SIZE + length])
                    del self._buffer[: HEADER_SIZE + length]
                    frame: dict[str, Any] = json.loads(body)
                    return frame
            wait = deadline - time.monotonic()
            if wait <= 0:
                return None
            ready, _, _ = select.select([self._sock], [], [], wait)
            if not ready:
                return None
            chunk = self._sock.recv(65536)
            if not chunk:
                return None
            self._buffer.extend(chunk)
