"""A Display endpoint that takes the terminal streams a Hub's tunnel dials."""

from __future__ import annotations

import queue
import socket
import tempfile
import threading
from contextlib import suppress
from pathlib import Path
from typing import Self

from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model import AcceptedMessage, ConnectMessage, ReadyMessage
from punt_lux.wire.model.framing import recv_message, send_message
from punt_lux.wire.model.machine_name import RememberedName
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY

__all__ = ["TunnelDisplay", "remember_machine_name"]


def remember_machine_name(paths: HubPaths) -> None:
    """Store a name, so that a Hub dials without waiting on a slow DNS lookup."""
    paths.prepare()
    hostname = socket.gethostname()
    RememberedName(paths.dir / "machine-name").write(hostname, hostname)


class TunnelDisplay:
    """Greet each dial as a Display does and keep the terminal ones for a viewer.

    A Hub's content dial is held open and otherwise ignored.
    """

    _path: Path
    _listener: socket.socket
    _streams: queue.Queue[socket.socket]
    _held: list[socket.socket]
    _thread: threading.Thread

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._path = Path(tempfile.mkdtemp(prefix="lux-")) / "display.sock"
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(str(self._path))
        self._listener.listen()
        self._listener.settimeout(0.05)
        self._streams = queue.Queue()
        self._held = []
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    @property
    def path(self) -> Path:
        return self._path

    def take(self, timeout: float = 10.0) -> socket.socket:
        """Return the next live terminal stream, waiting for the Hub to dial."""
        while True:
            stream = self._streams.get(timeout=timeout)
            if not self._is_closed(stream):
                return stream
            stream.close()

    def poll(self) -> socket.socket | None:
        """Return a terminal stream if the Hub has one waiting."""
        try:
            return self.take(timeout=0.001)
        except queue.Empty:
            return None

    def close(self) -> None:
        self._listener.close()
        self._thread.join(5)
        for sock in self._held:
            sock.close()
        while not self._streams.empty():
            self._streams.get().close()
        self._path.unlink(missing_ok=True)

    @staticmethod
    def _is_closed(stream: socket.socket) -> bool:
        stream.setblocking(False)
        try:
            return not stream.recv(1, socket.MSG_PEEK)
        except BlockingIOError:
            return False
        except OSError:
            return True
        finally:
            stream.setblocking(True)

    def _serve(self) -> None:
        listener = self._listener
        while listener.fileno() >= 0:
            with suppress(OSError):
                sock, _ = listener.accept()
                self._greet(sock)

    def _greet(self, sock: socket.socket) -> None:
        sock.settimeout(5)
        send_message(sock, ReadyMessage())
        message = recv_message(sock, CLIENT_VOCABULARY)
        assert isinstance(message, ConnectMessage)
        send_message(sock, AcceptedMessage(seq=1))
        sock.settimeout(None)
        if message.kind == "terminal":
            self._streams.put(sock)
        else:
            self._held.append(sock)
