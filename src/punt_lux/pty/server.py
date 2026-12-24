"""Single-threaded daemon coordinator with lifetime claim and idle shutdown."""

from __future__ import annotations

import os
import select
import socket
from contextlib import ExitStack
from pathlib import Path
from typing import Self

from punt_lux.pty.core import SessionCore
from punt_lux.pty.daemon_exchange import (
    SOCKET_ENVIRONMENT,
    TERMINAL_MARKER_ENVIRONMENT,
)
from punt_lux.pty.dispatch import SessionDispatch
from punt_lux.pty.launcher_catalogue import LauncherCatalogue
from punt_lux.pty.launcher_file import LauncherFile
from punt_lux.pty.peer_book import PeerBook
from punt_lux.terminal.daemon_claim import DaemonClaim
from punt_lux.terminal.local_endpoint import LocalEndpoint


class PtyServer:
    _claim: DaemonClaim
    _endpoint: LocalEndpoint
    _catalogue: LauncherCatalogue
    _core: SessionCore
    _dispatch: SessionDispatch
    _clients: PeerBook
    _stopping: bool

    def __new__(cls, path: Path, *, idle_timeout: float | None = 30.0) -> Self:
        self = super().__new__(cls)
        path = path.absolute()
        with ExitStack() as unwind:
            self._claim = DaemonClaim(path)
            unwind.callback(self._claim.close)
            self._endpoint = LocalEndpoint(path)
            unwind.callback(self._endpoint.close)
            self._catalogue = LauncherCatalogue(LauncherFile.default())
            self._core = SessionCore(catalogue=self._catalogue)
            self._dispatch = SessionDispatch(self._core)
            self._clients = PeerBook(self._dispatch, idle_timeout)
            unwind.pop_all()
        self._stopping = False
        # The menu helper is a client of this daemon and dials where it listens.
        os.environ[SOCKET_ENVIRONMENT] = str(path)
        os.environ[TERMINAL_MARKER_ENVIRONMENT] = "1"
        return self

    @property
    def session_count(self) -> int:
        return len(self._core.describe())

    def stop(self) -> None:
        self._stopping = True

    def run(self) -> None:
        try:
            while not self._stopping:
                self.tick()
        finally:
            self.close()

    def tick(self, timeout: float = 0.005) -> bool:
        self._clients.purge()
        self._catalogue.refresh()
        listener = self._endpoint.listener
        # Program output wakes the loop; the pump below does the reading.
        watched: list[socket.socket | int] = [
            listener,
            *self._clients.readers,
            *self._core.wake_descriptors(),
        ]
        ready, writable, _ = select.select(watched, self._clients.writers, [], timeout)
        if listener in ready:
            self._clients.accept(listener)
        self._clients.service(ready, writable)
        self._dispatch.pump()
        # ``self._stopping |= ...`` would read the flag before the call and write it
        # back after: a SIGTERM handler that ran in between would be overwritten.
        if self._clients.expired(len(self._core.describe())):
            self.stop()
        return not self._stopping

    def close(self) -> None:
        self._clients.close()
        self._endpoint.close()
        try:
            self._core.close()
        finally:
            self._claim.close()
