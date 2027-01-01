"""Held Hub connection owns the launcher callback; the keeper owns the windows."""

from __future__ import annotations

import asyncio
import logging
from typing import Self

from punt_lux.client.end_server import EndServer
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.pty.launcher_menu import LauncherMenu
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.service_registration import ServiceRegistration
from punt_lux.pty.terminal_ends import TerminalEnds
from punt_lux.pty.terminal_keeper import TerminalKeeper
from punt_lux.pty.terminal_requests import TerminalRequests
from punt_lux.pty.window_remover import WindowRemover

logger = logging.getLogger(__name__)


class TerminalMenu:
    _clients: TerminalClients
    _entries: LauncherMenu
    _keeper: TerminalKeeper
    _requests: TerminalRequests
    _service: ServiceRegistration

    def __new__(cls, clients: TerminalClients, daemon: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._entries = LauncherMenu(clients, daemon)
        self._keeper = TerminalKeeper.for_clients(
            daemon, clients, self._entries.refresh
        )
        self._requests = TerminalRequests(daemon)
        self._service = ServiceRegistration(TerminalRequests.SERVICE)
        return self

    @classmethod
    def local(cls) -> Self:
        """Serve the daemon this helper was started by, over the normal Hub."""
        daemon = DaemonExchange.local()
        remover = WindowRemover()
        ends = EndServer(TerminalEnds(daemon, remover).end)
        clients = TerminalClients(ends, daemon.path)
        remover.bind(clients)
        return cls(clients, daemon)

    async def serve(self) -> None:
        """Serve clicks, windows and entries together; all are up or none is.

        Raises:
            ProgrammerError: A task ended on a bug; the menu goes down with
                it instead of offering terminals that get no window.
        """
        tasks = [
            asyncio.create_task(self._keeper.serve()),
            asyncio.create_task(self._listen()),
            asyncio.create_task(self._entries.serve()),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in tasks:
                if task.done() and not task.cancelled():
                    task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _listen(self) -> None:
        while True:
            try:
                listener = self._clients.listener(
                    self._clicked, self._connected, self._requests.serve
                )
                await listener.listen()
            except ProgrammerError:
                raise
            except OSError:
                logger.debug(
                    "Terminal launcher Hub unavailable; retrying", exc_info=True
                )
            except Exception:
                logger.exception("Terminal launcher listener failed; retrying")
            finally:
                self._service.cancel()  # its connection is gone
                self._entries.disconnected()
            await asyncio.sleep(2)

    async def _clicked(self, callback: str) -> None:
        try:
            await self._entries.clicked(callback)
        except SessionRefusedError as error:
            logger.warning("Terminal not started: %s", error)
        except (OSError, ValueError):  # unreachable, or a reply nobody can read
            logger.exception("Terminal menu click failed; PTY owner remains live")

    async def _connected(self) -> None:
        # A restarted Hub holds none of the scenes the keeper showed.
        self._keeper.resync()
        self._service.start(self._clients.client().service.register)
        self._entries.connected()
