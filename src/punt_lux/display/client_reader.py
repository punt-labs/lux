"""ClientReader -- the recv / TLS-drain / frame / accept / dispatch pipeline.

Extracted from :class:`~punt_lux.display.socket_server.SocketListener`
(PY-IC-6): reading bytes off a readable client socket, draining any
decrypted records OpenSSL buffered, reframing them, answering each frame, and
dispatching each complete message is one cohesive concern -- distinct from the
accept, identity, and send concerns the listener keeps. It reaches back into its
host only to remove a departed client and to test whether one is still
connected mid-dispatch, both narrowed to the :class:`ClientHost` protocol.

Every frame a client sends is numbered and answered by a
:class:`~punt_lux.display.frame_answerer.FrameAnswerer` before it is handled.
"""

from __future__ import annotations

import logging
import socket
import ssl
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.frame_answerer import FrameAnswerer
from punt_lux.display.want_write_state import WantWriteState
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from punt_lux.wire.model.numbered_frames import NumberedFrames

if TYPE_CHECKING:
    from punt_lux.display.client_host_port import ClientHost
    from punt_lux.display.client_registry import ClientRegistry
    from punt_lux.display.client_sender import ClientSender
    from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
    from punt_lux.wire.model import FrameReader, Message

logger = logging.getLogger(__name__)

__all__ = ["ClientReader"]

# One kernel read per pass; a promoted TLS socket's leftover records drain via
# pending() in the same pass rather than waiting on the next select wake-up.
_RECV_CHUNK = 65536


@final
class ClientReader:
    """Reads framed messages off a readable client socket and dispatches them."""

    _registry: ClientRegistry
    _want_write: WantWriteState
    _callbacks: SocketListenerCallbacks
    _host: ClientHost
    _answerer: FrameAnswerer
    _frames: dict[int, NumberedFrames]
    __slots__ = (
        "_answerer",
        "_callbacks",
        "_frames",
        "_host",
        "_registry",
        "_want_write",
    )

    def __new__(
        cls,
        *,
        registry: ClientRegistry,
        callbacks: SocketListenerCallbacks,
        host: ClientHost,
        sender: ClientSender,
    ) -> Self:
        self = super().__new__(cls)
        self._answerer = FrameAnswerer(sender=sender, host=host, callbacks=callbacks)
        self._registry = registry
        self._want_write = WantWriteState()
        self._frames = {}
        self._callbacks = callbacks
        self._host = host
        return self

    def writable_sockets(
        self, fd_to_client: dict[int, socket.socket]
    ) -> list[socket.socket]:
        """Return the live sockets whose ``recv()`` is waiting on writability.

        The listener's ``poll_clients`` adds these to its write-select so a
        TLS ``recv()`` that raised ``SSLWantWriteError`` is retried once the
        socket can write, not left waiting on a read that will never come.
        """
        return self._want_write.sockets(fd_to_client)

    def forget(self, fd: int) -> None:
        """Drop ``fd``'s want-write flag and frame numbering -- the client is done."""
        self._want_write.set(fd, wants=False)
        self._frames.pop(fd, None)

    def clear(self) -> None:
        """Drop every client's want-write flag and numbering -- shutdown."""
        self._want_write.clear()
        self._frames.clear()

    def read(self, sock: socket.socket) -> None:
        """Read + dispatch; an SSL want-error means more I/O is needed, not death."""
        fd = sock.fileno()
        self._want_write.set(fd, wants=False)
        reader = self._registry.reader_for(fd)
        if reader is None:
            return
        try:
            data = sock.recv(_RECV_CHUNK)
            if not data:
                self._host.remove_client(sock)
                return
            reader.feed(data)
            self._drain_tls_backlog(sock, reader)
            self._dispatch(sock, reader)
        except (ssl.SSLWantWriteError, ssl.SSLWantReadError) as exc:
            # want-write is tracked for the next write-select; a plain
            # want-read (not a full TLS record yet) just retries later.
            self._want_write.set(fd, wants=isinstance(exc, ssl.SSLWantWriteError))
        except (ConnectionError, OSError) as exc:
            self._callbacks.on_error("warning", str(exc), "client_connection")
            self._host.remove_client(sock)

    @staticmethod
    def _drain_tls_backlog(sock: socket.socket, reader: FrameReader) -> None:
        """Feed any decrypted records OpenSSL buffered while the fd is select-quiet.

        An :class:`ssl.SSLSocket` can hold one or more fully-decrypted records
        in its own buffer after ``recv()`` returns -- data the kernel fd no
        longer reports as readable, so ``select`` would never wake the poll
        loop to collect it. Draining ``pending()`` in the same read pass keeps
        a promoted cross-host frame from stranding until the next unrelated
        network event. A plain :class:`socket.socket` (the ``AF_UNIX`` leg)
        has no such buffer and is left untouched.
        """
        while isinstance(sock, ssl.SSLSocket) and sock.pending():
            more = sock.recv(_RECV_CHUNK)
            if not more:
                break
            reader.feed(more)

    def _dispatch(self, sock: socket.socket, reader: FrameReader) -> None:
        """Answer and dispatch every complete frame ``sock``'s reader now holds."""
        fd = sock.fileno()
        frames = self._frames.get(fd)
        if frames is None:
            frames = self._frames[fd] = NumberedFrames(reader, CLIENT_VOCABULARY)
        for arrival in frames.arrivals(lambda: self._is_hub(fd)):
            msg = self._answerer.answer(sock, frames, arrival)
            if not self._host.is_client(sock):
                return
            if msg is not None and not self._on_message(sock, msg):
                return

    def _is_hub(self, fd: int) -> bool:
        return self._registry.kind_of(fd) == "hub"

    def _on_message(self, sock: socket.socket, msg: Message) -> bool:
        """Dispatch an accepted message; whether the client is still connected."""
        fd = sock.fileno()
        logger.debug("Received %s from fd=%s", type(msg).__name__, fd)
        try:
            self._callbacks.on_message(sock, msg)
        except ProgrammerError:
            raise
        except Exception as exc:  # handler boundary: no reply may be skipped
            # A request whose handling raised leaves no reply, and the Hub
            # matches replies to requests by order, so the connection ends.
            logger.exception("Handling %s from fd %d failed", type(msg).__name__, fd)
            self._callbacks.on_error("error", str(exc), "message_handler")
            self._host.remove_client(sock)
            return False
        return self._host.is_client(sock)  # removed during handle (e.g. send failed)
