"""Start a terminal on the daemon, and say on screen why one did not start."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Self

from punt_lux.client.window_launch import WindowLaunch
from punt_lux.kernel.peer_text import PeerText
from punt_lux.pty.daemon_exchange import SessionRefusedError
from punt_lux.pty.refusal_frame import RefusalFrame
from punt_lux.wire.stream.new_request import NewRequest

if TYPE_CHECKING:
    from punt_lux.pty.daemon_exchange import DaemonExchange
    from punt_lux.pty.menu_clients import TerminalClients

logger = logging.getLogger(__name__)


class TerminalStart:
    """Ask the daemon for one new terminal; show a failure, then raise it.

    The window of the new terminal is the keeper's to show.
    """

    _daemon: DaemonExchange
    _clients: TerminalClients
    _refusal: RefusalFrame

    def __new__(cls, clients: TerminalClients, daemon: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._daemon, self._refusal = daemon, RefusalFrame(clients)
        self._clients = clients
        return self

    async def start(self, launcher: str, label: str = "") -> None:
        """Start ``launcher``; the empty name is New terminal.

        Raises:
            OSError: The daemon is unreachable, hung up or did not answer in time.
            SessionRefusedError: The daemon refused (the limit is reached, or the
                launcher is gone) or answered nonsense.
        """
        try:
            if WindowLaunch.current():
                with self._clients.launches.starting():
                    self._clients.launches.started(await self._ask(launcher))
            else:
                await self._ask(launcher)
        except (OSError, SessionRefusedError) as failure:
            try:
                described = label or (
                    "This program" if len(launcher) == 64 else launcher
                )
                await self._refusal.show(described, failure)
            except OSError as error:  # the failure still reaches the caller's log
                logger.warning("Failure not shown: %s", PeerText(str(error)).logged())
            raise failure

    async def _ask(self, launcher: str) -> str:
        request = NewRequest(2, launcher=launcher)
        reply = await asyncio.to_thread(self._daemon.ask, request)
        session = reply.result.get("session")
        if not isinstance(session, str) or not session:
            raise SessionRefusedError("luxd-pty answered new without a session")
        logger.info("Terminal %s started", session)
        return session
