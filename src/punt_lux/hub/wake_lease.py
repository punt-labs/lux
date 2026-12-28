"""Keep a tool session's lease alive while its notice connection is open."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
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
    __slots__ = ("_every", "_lifecycle", "_scope")

    def __new__(cls, lifecycle: ClientLifecycle, scope: Scope, every: float) -> Self:
        """Renew ``scope``'s connection every ``every`` seconds."""
        self = super().__new__(cls)
        self._lifecycle = lifecycle
        self._scope = scope
        self._every = every
        return self

    async def run(self) -> None:
        """Renew now and then on the interval, until cancelled."""
        while True:
            self._lifecycle.contact(self._scope)
            await asyncio.sleep(self._every)
