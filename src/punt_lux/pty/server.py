"""Single-threaded daemon coordinator with lifetime claim and idle shutdown."""

from __future__ import annotations

import os
import select
import socket
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Self

from punt_lux.pty.carried_state import CarriedState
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
from punt_lux.terminal.inheritance import Inheritance
from punt_lux.terminal.local_endpoint import LocalEndpoint

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields


class PtyServer:
    _claim: DaemonClaim
    _endpoint: LocalEndpoint
    _catalogue: LauncherCatalogue
    _core: SessionCore
    _dispatch: SessionDispatch
    _clients: PeerBook
    _stopping: bool

    def __new__(cls, path: Path, *, idle_timeout: float | None = 30.0) -> Self:
        path = path.absolute()
        with ExitStack() as unwind:
            claim = DaemonClaim(path)
            unwind.callback(claim.close)
            endpoint = LocalEndpoint(path)
            unwind.callback(endpoint.close)
            self = cls._assemble(claim, endpoint, idle_timeout)
            unwind.pop_all()
        return self

    @classmethod
    def from_record(cls, record: RecordFields, idle_timeout: float | None) -> Self:
        """Carry on serving what the daemon code before this one handed over."""
        carried = CarriedState(record)
        held = carried.socket
        self = cls._assemble(held.claim(), held.endpoint(), idle_timeout)
        carried.restore(self._core, self._dispatch)
        # ``exec`` needed these open; no program this daemon starts may hold one.
        Inheritance.withhold(self.inherited_descriptors)
        return self

    @classmethod
    def _assemble(
        cls,
        claim: DaemonClaim,
        endpoint: LocalEndpoint,
        idle_timeout: float | None,
    ) -> Self:
        self = super().__new__(cls)
        self._claim, self._endpoint = claim, endpoint
        self._catalogue = LauncherCatalogue(LauncherFile.default())
        self._core = SessionCore(catalogue=self._catalogue)
        self._dispatch = SessionDispatch(self._core)
        self._clients = PeerBook(self._dispatch, idle_timeout)
        self._stopping = False
        # The menu helper is a client of this daemon and dials where it listens.
        os.environ[SOCKET_ENVIRONMENT] = str(endpoint.path)
        os.environ[TERMINAL_MARKER_ENVIRONMENT] = "1"
        return self

    @property
    def inherited_descriptors(self) -> tuple[int, ...]:
        """What a hand-over to new daemon code must leave open."""
        return (
            self._claim.descriptor,
            self._endpoint.listener.fileno(),
            *self._core.inherited_descriptors,
        )

    @property
    def terminals(self) -> tuple[str, ...]:
        """The names of the terminals held."""
        return tuple(session.label for session in self._core.sessions)

    def end_finished(self) -> None:
        """Remove ended sessions before their record is taken for the last time."""
        self._core.end_finished()

    def record(self) -> dict[str, object]:
        """Return everything new daemon code needs to carry on serving."""
        device, inode = self._endpoint.identity
        return {
            "lock": self._claim.descriptor,
            "listener": self._endpoint.listener.fileno(),
            "socket": str(self._endpoint.path),
            "device": device,
            "inode": inode,
            "theme": self._dispatch.themes.theme,
            "core": self._core.record(),
        }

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
