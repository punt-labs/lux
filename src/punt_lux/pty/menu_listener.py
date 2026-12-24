"""Held Hub connection owns the launcher callback; the keeper owns the windows."""

from __future__ import annotations

import asyncio
import logging
from typing import Self

from punt_lux.client.retry_delay import RetryDelay
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.menu_projection import TerminalProjection
from punt_lux.pty.service_registration import ServiceRegistration
from punt_lux.pty.terminal_ends import TerminalEnds
from punt_lux.pty.terminal_keeper import TerminalKeeper
from punt_lux.pty.terminal_requests import TerminalRequests
from punt_lux.pty.window_remover import WindowRemover

logger = logging.getLogger(__name__)


class TerminalMenu:
    _clients: TerminalClients
    _projection: TerminalProjection
    _keeper: TerminalKeeper
    _requests: TerminalRequests
    _service: ServiceRegistration
    _retry: RetryDelay

    def __new__(cls, clients: TerminalClients, daemon: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._projection = TerminalProjection(clients, daemon)
        self._keeper = TerminalKeeper.for_clients(daemon, clients)
        self._requests = TerminalRequests(daemon)
        self._service = ServiceRegistration(TerminalRequests.SERVICE)
        self._retry = RetryDelay(2.0, 30.0)
        return self

    @classmethod
    def local(cls) -> Self:
        """Serve the daemon this helper was started by, over the normal Hub."""
        daemon = DaemonExchange.local()
        remover = WindowRemover()
        clients = TerminalClients.for_handler(TerminalEnds(daemon, remover).end)
        remover.bind(clients)
        return cls(clients, daemon)

    async def serve(self) -> None:
        """Serve clicks and windows together; the menu is only up while both are.

        Raises:
            ProgrammerError: Either task ended on a bug; the menu goes down with
                it instead of offering terminals that get no window.
        """
        keeper = asyncio.create_task(self._keeper.serve())
        listening = asyncio.create_task(self._listen())
        try:
            await asyncio.wait({keeper, listening}, return_when=asyncio.FIRST_COMPLETED)
            for task in (keeper, listening):
                if task.done() and not task.cancelled():
                    task.result()
        finally:
            keeper.cancel()
            listening.cancel()
            await asyncio.gather(keeper, listening, return_exceptions=True)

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
                logger.warning("Terminal launcher Hub unavailable; retrying")
            except Exception:
                logger.exception("Terminal launcher listener failed; retrying")
            finally:
                self._service.cancel()  # its connection is gone
            await asyncio.sleep(self._retry.advance())

    async def _clicked(self, callback: str) -> None:
        try:
            await self._projection.clicked(callback)
        except SessionRefusedError as error:
            logger.warning("Terminal not started: %s", error)
        except OSError:
            logger.exception("Terminal menu click failed; PTY owner remains live")

    async def _connected(self) -> None:
        self._retry.reset()
        # A restarted Hub holds none of the scenes the keeper showed.
        self._keeper.resync()
        self._service.start(self._clients.client().service.register)
        try:
            await self._projection.connected()
        except (OSError, SessionRefusedError):
            logger.exception(
                "Terminal launcher registration failed; listener remains live"
            )
