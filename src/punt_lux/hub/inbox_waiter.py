"""``RecvWaiter`` -- one parked ``topic_recv`` wait registered with an inbox.

A waiter is the record that makes a cancelled or timed-out wait removable: the
inbox holds it while the wait is parked, a producer hands it one message, and
``close`` ends it. Its fields change only under the owning inbox's lock; the
only thing done from a producer's thread is waking the wait's own event loop.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.hub.admitted_message import AdmittedMessage
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.observer import ObserverMessage

logger = logging.getLogger(__name__)

__all__ = ["RecvWaiter"]


@final
class RecvWaiter:
    """A parked wait: its wake-up future, the message handed to it, whether it ended."""

    _connection_id: ConnectionId
    _loop: asyncio.AbstractEventLoop
    _woken: asyncio.Future[None]
    # None until a producer hands this waiter a message; the documented
    # "nothing delivered yet" state, not an absence of design.
    _message: AdmittedMessage | None
    _is_ended: bool
    __slots__ = ("_connection_id", "_is_ended", "_loop", "_message", "_woken")

    def __new__(
        cls, loop: asyncio.AbstractEventLoop, connection_id: ConnectionId
    ) -> Self:
        self = super().__new__(cls)
        self._connection_id = connection_id
        self._loop = loop
        self._woken = loop.create_future()
        self._message = None
        self._is_ended = False
        return self

    @property
    def woken(self) -> asyncio.Future[None]:
        """Return the future a wait parks on; it completes on a hand-off or an end."""
        return self._woken

    @property
    def is_ended(self) -> bool:
        """Return whether the inbox closed under this waiter."""
        return self._is_ended

    def hand(self, admitted: AdmittedMessage) -> bool:
        """Give this waiter ``admitted`` and wake it; ``False`` if its loop is gone.

        A closed loop is logged at WARNING: the wait it served can never resume.
        """
        self._message = admitted
        if self._wake():
            return True
        self._message = None
        logger.warning(
            "%s dropping a parked wait whose event loop has closed",
            self._connection_id,
        )
        return False

    def end(self) -> None:
        """Mark the inbox closed under this waiter and wake it."""
        self._is_ended = True
        self._wake()

    def is_ended_empty(self) -> bool:
        """Return whether the inbox closed under this waiter before handing it one."""
        return self._is_ended and self._message is None

    def take_message(self) -> AdmittedMessage | None:
        """Return and clear the message handed to this waiter, if any."""
        message, self._message = self._message, None
        return message

    def take_delivery(self) -> ObserverMessage | None:
        """Return and clear the observer message handed to this waiter, if any."""
        admitted, self._message = self._message, None
        return None if admitted is None else admitted.message

    def _wake(self) -> bool:
        try:
            self._loop.call_soon_threadsafe(self._complete)
        except RuntimeError:  # the loop closed: nobody is left to wake
            return False
        return True

    def _complete(self) -> None:
        if not self._woken.done():
            self._woken.set_result(None)
