"""Keep the terminal service registered with the Hub while a connection lives."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.kernel.peer_text import PeerText
from punt_lux.pty.retry_pacing import RetryPacing
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


class RegistrationLoop:
    """Register one service, retrying what may still pass, until it is decided.

    A reconnect can reach the Hub before it has freed the key the old leg held, so
    that refusal is marked retryable and is retried at a capped back-off, as is a
    transport failure (the Hub cannot be reached). Any other refusal can never
    succeed and is reported once. Any other exception is a bug, not a condition to
    wait out: it propagates and ends the loop.
    """

    FIRST_DELAY_S: ClassVar[float] = 0.5
    CAP_S: ClassVar[float] = 30.0
    REPEAT_EVERY: ClassVar[int] = 10  # attempts between reminders once capped

    _service: str

    def __new__(cls, service: str) -> Self:
        self = super().__new__(cls)
        self._service = service
        return self

    async def run(self, register: Callable[[str], Awaitable[object]]) -> None:
        """Call ``register`` until the Hub accepts or finally refuses the service."""
        pacing = RetryPacing(self.FIRST_DELAY_S, self.CAP_S, self.REPEAT_EVERY)
        while True:
            served = await self._attempt(register)
            if not isinstance(served, OpError):
                if pacing.worth_reporting_success():
                    logger.info(
                        "Terminal service registered after %d attempts",
                        pacing.attempts_made,
                    )
                return
            if not served.retryable:
                logger.error(
                    "Terminal service registration refused (%s), so relayed "
                    "%s requests will not reach this daemon: %s",
                    served.code,
                    self._service,
                    PeerText(served.reason).logged(),
                )
                return
            pause = pacing.refused()
            if pause.log:
                logger.warning(
                    "Terminal service registration refused (%s) %d times; "
                    "retrying every %.0fs: %s",
                    served.code,
                    pause.attempt,
                    pause.next_delay,
                    PeerText(served.reason).logged(),
                )
            await asyncio.sleep(pause.delay)

    async def _attempt(self, register: Callable[[str], Awaitable[object]]) -> object:
        """Call ``register`` once.

        Only a transport failure (an ``OSError``: the Hub is down or the
        connection dropped) is returned as a retryable refusal. Any other
        exception is a bug, not something a retry can cure.
        """
        try:
            return await register(self._service)
        except OSError as error:
            return OpError(
                code="fault",
                reason="the Hub could not be reached: "
                + (str(error) or type(error).__name__),
                retryable=True,
            )


class ServiceRegistration:
    """Run a registration loop in the background for as long as a connection lives.

    Any exception that ends the loop is logged once with its traceback. Starting
    again, on the next handshake, or cancelling when the connection closes, ends
    the previous try.
    """

    _loop: RegistrationLoop
    _task: asyncio.Task[None] | None  # absent until the first handshake

    def __new__(cls, service: str) -> Self:
        self = super().__new__(cls)
        self._loop = RegistrationLoop(service)
        self._task = None
        return self

    def start(self, register: Callable[[str], Awaitable[object]]) -> None:
        """Begin registering through ``register``, replacing any earlier attempt."""
        self.cancel()
        self._task = asyncio.create_task(self._loop.run(register))
        self._task.add_done_callback(self._report_crash)

    def cancel(self) -> None:
        """End the current attempt, because its connection is gone."""
        if self._task is not None:
            self._task.cancel()

    async def settled(self) -> None:
        """Wait until the current attempt has registered or given up."""
        if self._task is not None:
            await asyncio.wait({self._task})

    @staticmethod
    def _report_crash(task: asyncio.Task[None]) -> None:
        if not task.cancelled() and task.exception() is not None:
            logger.error(
                "Terminal service registration stopped", exc_info=task.exception()
            )
