"""Daemon composition: local owner plus optional long-lived Terminal launcher."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Self

from punt_lux.pty.carried_state import CarriedState
from punt_lux.pty.handover import Handover
from punt_lux.pty.handover_record import HandoverRecord
from punt_lux.pty.installed_build import InstalledBuild
from punt_lux.pty.menu_process import MenuProcess
from punt_lux.pty.server import PtyServer
from punt_lux.service.handover_files import HandoverOutcome


class PtyApplication:
    _server: PtyServer
    _menu: MenuProcess | None
    _handover: Handover

    def __new__(cls, path: Path, *, menu: bool = True, record: int = -1) -> Self:
        """Serve on ``path``, carrying on from ``record`` unless there is none.

        ``record`` is the descriptor the daemon code before this one left.
        """
        server = cls._serving(path, None if menu else 30, record)
        try:
            self = super().__new__(cls)
            self._server = server
            self._menu = MenuProcess() if menu else None
            build = InstalledBuild.running(path.absolute(), menu=menu)
            self._handover = Handover(server, self._menu, build)
        except BaseException:
            server.close()
            raise
        if record >= 0:
            HandoverOutcome("kept", server.terminals).write()
        return self

    @staticmethod
    def rehearse(record: int) -> None:
        """Restore every screen of ``record``, touching no pty or socket."""
        CarriedState(HandoverRecord.read(record)).rehearse()

    @staticmethod
    def _serving(path: Path, idle_timeout: float | None, record: int) -> PtyServer:
        if record < 0:
            return PtyServer(path, idle_timeout=idle_timeout)
        fields = HandoverRecord.read(record)
        os.close(record)
        return PtyServer.from_record(fields, idle_timeout)

    def stop(self) -> None:
        self._server.stop()
        self._handover.stop()
        if self._menu is not None:
            self._menu.request_stop()

    @property
    def handover(self) -> Handover:
        """What a request for new code is put to."""
        return self._handover

    def run(self) -> None:
        try:
            if self._menu is not None:
                self._menu.start()
            while self._server.tick():
                if self._menu is not None:
                    self._menu.poll()
                self._handover.advance()
        finally:
            # A restart that ends programs says which ones.
            HandoverOutcome("ended", self._server.terminals).write()
            try:
                self._handover.close()
                if self._menu is not None:
                    self._menu.close()
            finally:
                self._server.close()
