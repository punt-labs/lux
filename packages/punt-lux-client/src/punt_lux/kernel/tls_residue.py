"""Clear what a failed TLS call leaves on its thread.

OpenSSL keeps errors in a queue per thread, and CPython leaves there the one a failed
write puts in it. Every later non-blocking TLS socket on that thread that has nothing
to do then raises the old error instead of asking to wait, so one dead peer takes the
healthy links down with it. Starting a handshake empties the queue, and one over
memory buffers needs no peer.
"""

from __future__ import annotations

import contextlib
import logging
import ssl
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from types import TracebackType

__all__ = ["TLS_CALL", "TlsResidue"]

logger = logging.getLogger(__name__)

# The answers of a healthy socket, which leave nothing behind and come constantly.
_WOULD_BLOCK = (ssl.SSLWantReadError, ssl.SSLWantWriteError, BlockingIOError)


@final
class TlsResidue:
    """Guard a TLS call so that its failure stays with its own socket.

    Enter it around every call that reads from or writes to a TLS socket on a thread
    that serves other TLS sockets. It costs next to nothing unless the call fails.
    """

    _context: ssl.SSLContext
    __slots__ = ("_context",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        # The handshake is never finished, so there is no name to verify.
        self._context.check_hostname = False
        return self

    def __enter__(self) -> None:
        """Guard the calls in the block."""

    def __exit__(
        self,
        kind: type[BaseException] | None,  # None: the block raised nothing
        error: BaseException | None,  # None: the block raised nothing
        trace: TracebackType | None,  # None: the block raised nothing
    ) -> None:
        """Empty this thread's error queue if the call failed; raise on as before."""
        if isinstance(error, OSError) and not isinstance(error, _WOULD_BLOCK):
            self._clear()

    def _clear(self) -> None:
        # A TLS failure of the clearing itself must not replace the error of the
        # caller's own call, so it is logged and dropped.
        try:
            with contextlib.suppress(ssl.SSLWantReadError):
                self._context.wrap_bio(ssl.MemoryBIO(), ssl.MemoryBIO()).do_handshake()
        except ssl.SSLError:
            logger.warning("could not clear a failed TLS call", exc_info=True)


# Holds no state of a call, so every thread shares it.
TLS_CALL = TlsResidue()
