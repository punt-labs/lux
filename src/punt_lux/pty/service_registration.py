"""Keep the terminal service registered with the Hub while a connection lives."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


class ServiceRegistration:
    """Register one service in the background, retrying what the Hub says may pass.

    A reconnect can reach the Hub before it has freed the key the old leg held, so
    that refusal is marked retryable and is retried at a capped back-off for as
    long as the connection lives. Any other refusal can never succeed and is
    reported once. Starting again, on the next handshake, ends the previous try.
    """

    FIRST_DELAY_S: ClassVar[float] = 0.5
    CAP_S: ClassVar[float] = 30.0

    _service: str
    _task: asyncio.Task[None] | None  # absent until the first handshake

    def __new__(cls, service: str) -> Self:
        self = super().__new__(cls)
        self._service = service
        self._task = None
        return self

    def start(self, register: Callable[[str], Awaitable[object]]) -> None:
        """Begin registering through ``register``, replacing any earlier attempt."""
        if self._task is not None:
            self._task.cancel()
        self._task = asyncio.create_task(self._register(register))
        self._task.add_done_callback(self._report_crash)

    async def settled(self) -> None:
        """Wait until the current attempt has registered or given up."""
        if self._task is not None:
            await asyncio.wait({self._task})

    async def _register(self, register: Callable[[str], Awaitable[object]]) -> None:
        delay = self.FIRST_DELAY_S
        for attempt in range(1, 1 << 30):
            served = await register(self._service)
            if not isinstance(served, OpError):
                if attempt > 1:
                    logger.info(
                        "Terminal service registered after %d attempts", attempt
                    )
                return
            if not served.retryable:
                logger.error(
                    "Terminal service registration refused (%s), so relayed "
                    "terminal requests will not reach this daemon: %s",
                    served.code,
                    served.reason,
                )
                return
            if attempt == 1:
                logger.warning(
                    "Terminal service registration refused (%s); retrying: %s",
                    served.code,
                    served.reason,
                )
            await asyncio.sleep(delay)
            delay = min(delay * 2, self.CAP_S)

    @staticmethod
    def _report_crash(task: asyncio.Task[None]) -> None:
        if not task.cancelled() and task.exception() is not None:
            logger.error(
                "Terminal service registration stopped", exc_info=task.exception()
            )
