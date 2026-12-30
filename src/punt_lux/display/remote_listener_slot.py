"""Reload the optional remote TLS bind independently of the primary listener."""

from __future__ import annotations

import logging
import ssl
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.cross_host_address import CrossHostAddress
from punt_lux.trust.display_tls_settings import DisplayTlsSettings

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable
    from pathlib import Path

__all__ = ["RemoteListenerSlot"]

logger = logging.getLogger(__name__)

_POLL_SECONDS = 0.5
type _FileRevision = tuple[int, int, int, int]
type _Revision = tuple[_FileRevision, _FileRevision | None]


@final
class RemoteListenerSlot:
    """Own the saved remote listener and its context for future accepts."""

    _directory: Path
    _clock: Callable[[], float]
    _due: float
    _revision: _Revision | None
    _binding: tuple[CrossHostAddress, ssl.SSLContext] | None
    _last_failure: str | None
    __slots__ = (
        "_binding",
        "_clock",
        "_directory",
        "_due",
        "_last_failure",
        "_revision",
    )

    def __new__(cls, directory: Path, clock: Callable[[], float]) -> Self:
        self = super().__new__(cls)
        self._directory = directory
        self._clock = clock
        self._due = float("-inf")
        self._revision = None
        self._binding = None
        self._last_failure = None
        return self

    def poll(self, primary: tuple[str, int]) -> None:
        """Poll twice per second at most, retaining the current bind on error."""
        now = self._clock()
        if now < self._due:
            return
        self._due = now + _POLL_SECONDS
        try:
            self._refresh(primary)
        except (OSError, ValueError) as exc:
            reason = str(exc)
            if reason != self._last_failure:
                logger.warning("cannot load saved remote Display listener: %s", reason)
                self._last_failure = reason
        else:
            self._last_failure = None

    def acceptor(self) -> tuple[socket.socket, ssl.SSLContext] | None:
        """Return the remote socket and context, retrying a pending bind."""
        if self._binding is None:
            return None
        address, context = self._binding
        address.retry()
        return None if (sock := address.sock) is None else (sock, context)

    def close(self) -> None:
        """Close only the remote listening socket, never its accepted connections."""
        if self._binding is not None:
            self._binding[0].close()
            self._binding = None

    def _refresh(self, primary: tuple[str, int]) -> None:
        endpoint_revision = self._stat("display.json")
        if endpoint_revision is None:
            self.close()
            self._revision = None
            return
        revision = (endpoint_revision, self._stat("display.pem"))
        if revision == self._revision:
            return
        settings = DisplayTlsSettings.remote_display_settings(directory=self._directory)
        if settings is None:
            return
        endpoint = (settings.bind_address(), settings.port)
        if endpoint == primary:
            self.close()
        else:
            self._bind(endpoint, settings.context(ssl.Purpose.CLIENT_AUTH))
        self._revision = revision

    def _bind(self, endpoint: tuple[str, int], context: ssl.SSLContext) -> None:
        if self._binding is not None and self._binding[0].endpoint == endpoint:
            self._binding = (self._binding[0], context)
            return
        address = CrossHostAddress(*endpoint, self._clock)
        address.bind()
        self.close()
        self._binding = (address, context)
        address.report()

    def _stat(self, name: str) -> _FileRevision | None:
        try:
            stat = (self._directory / name).stat()
        except FileNotFoundError:
            return None
        return stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size
