"""Keep a tool session's lease alive while its notice connection is open."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.wire.model.scope import Scope

__all__ = ["WakeLease"]


@final
class WakeLease:
    """Renew one connection's lease on a timer.

    An idle Claude Code session makes no tool calls, and the lease sweep would
    drop its inbox and subscriptions, leaving nothing for a click to reach. The
    open notice connection shows the session is still there. Renewal only ever
    extends a registered session; it never creates one.
    """

    _lifecycle: ClientLifecycle
    _scope: Scope
    _every: float
    _renewed: Callable[[], None]
    __slots__ = ("_every", "_lifecycle", "_renewed", "_scope")

    def __new__(
        cls,
        lifecycle: ClientLifecycle,
        scope: Scope,
        every: float,
        renewed: Callable[[], None],
    ) -> Self:
        """Renew ``scope``'s connection every ``every`` seconds, then ``renewed``."""
        self = super().__new__(cls)
        self._lifecycle = lifecycle
        self._scope = scope
        self._every = every
        self._renewed = renewed
        return self

    async def hold(self, serving: Coroutine[object, object, None]) -> None:
        """Run ``serving`` with the lease renewed, until either of them ends.

        A connection that stops renewing would look alive while its session
        lapsed, so a renewal failure ends the serving too and escapes here.
        """
        tasks = (asyncio.create_task(serving), asyncio.create_task(self._renew()))
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _renew(self) -> None:
        while True:
            self._lifecycle.contact(self._scope)
            self._renewed()
            await asyncio.sleep(self._every)
