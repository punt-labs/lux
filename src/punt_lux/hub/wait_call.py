"""``WaitCall`` -- one ``topic_recv`` call parked on its waiter."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.inbox_waiter import RecvWaiter
    from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["WaitCall"]


@final
class WaitCall:
    """A call waiting on its waiter, and what happens when it ends or is cancelled.

    The inbox hands over the two things that end a wait: ``conclude``, which turns a
    woken or timed-out waiter into the call's result, and ``abandon``, which
    deregisters a cancelled waiter and takes back any message it was handed.
    """

    _waiter: RecvWaiter
    _abandon: Callable[[RecvWaiter], None]
    _conclude: Callable[[RecvWaiter], ObserverMessage | None]
    __slots__ = ("_abandon", "_conclude", "_waiter")

    def __new__(
        cls,
        waiter: RecvWaiter,
        abandon: Callable[[RecvWaiter], None],
        conclude: Callable[[RecvWaiter], ObserverMessage | None],
    ) -> Self:
        self = super().__new__(cls)
        self._waiter = waiter
        self._abandon = abandon
        self._conclude = conclude
        return self

    async def run(self, timeout: float) -> ObserverMessage | None:
        """Park until a hand-off, a close or ``timeout``, then conclude the waiter.

        A call that leaves the wait any way but a normal return, cancelled or
        failed, abandons its waiter, so the message it may have been handed goes
        back to the inbox, and re-raises.
        """
        try:
            await asyncio.wait({self._waiter.woken}, timeout=timeout)
        except BaseException:
            self._abandon(self._waiter)
            raise
        return self._conclude(self._waiter)
