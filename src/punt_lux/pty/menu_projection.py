"""The "New terminal" menu entry: register it, and start a shell per click."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.wire.operations import OpError
from punt_lux.wire.stream.new_request import NewRequest

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from punt_lux.pty.menu_clients import TerminalClients

logger = logging.getLogger(__name__)

_SERVICE_RETRY_S = (0.1, 0.2, 0.4, 0.8, 1.6)  # seconds between registration tries


async def _register_service(register: Callable[[str], Awaitable[object]]) -> None:
    """Register ``terminal``, retrying a refusal with a bounded back-off.

    A reconnect can reach the Hub before it has freed the key the old leg held,
    so a refusal is not final until the retries are spent.
    """
    for delay in (*_SERVICE_RETRY_S, None):
        served = await register("terminal")
        if not isinstance(served, OpError):
            return
        if delay is None:
            logger.error(
                "Terminal service registration refused, so relayed terminal "
                "requests will not reach this daemon; another connection may "
                "hold the service: %s",
                served.reason,
            )
            return
        logger.warning(
            "Terminal service registration refused (%s); retrying in %.1fs",
            served.reason,
            delay,
        )
        await asyncio.sleep(delay)


class TerminalProjection:
    """The one menu entry; its callback id ties registration to its clicks.

    The window of each new shell is the keeper's to show, not this entry's.
    """

    _ENTRY_ID: ClassVar[str] = "terminal"
    _clients: TerminalClients
    _daemon: DaemonExchange
    _callback: str

    def __new__(cls, clients: TerminalClients, daemon: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._clients, self._daemon = clients, daemon
        self._callback = cls._ENTRY_ID
        return self

    async def connected(self) -> None:
        """Register fresh after every handshake; start no shell unasked.

        The helper also registers the ``terminal`` service, so the Hub can relay
        typed requests to it; the registration is withdrawn with the connection.

        The entry carries no frame id: a frame id would make the display raise
        an existing frame locally, and a repeat click would never reach here.
        """
        result = await self._clients.client().callback.register(
            self._callback, "New terminal"
        )
        if isinstance(result, OpError):
            logger.warning("Terminal menu registration refused: %s", result.reason)
        await _register_service(self._clients.client().service.register)

    async def clicked(self, callback: str) -> None:
        """Start a new shell on the daemon for each click on the entry.

        Raises:
            OSError: The daemon is unreachable, hung up or did not answer in time.
            SessionRefusedError: The daemon refused (the limit is reached) or
                answered nonsense.
        """
        if callback != self._callback:
            return
        reply = await asyncio.to_thread(self._daemon.ask, NewRequest(2))
        session = reply.result.get("session")
        if not isinstance(session, str) or not session:
            raise SessionRefusedError("luxd-pty answered new without a session")
        logger.info("Terminal %s started", session)
