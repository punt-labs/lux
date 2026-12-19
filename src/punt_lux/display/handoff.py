"""Handoff -- the render thread's end of the two queues it shares with connections."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.inbox import Inbox
from punt_lux.display.connection.outbound import Interaction, Reply
from punt_lux.display.connection.outbox import Outbox
from punt_lux.display.connection.wake_gate import WakeGate
from punt_lux.display.display_log import DisplayLog

if TYPE_CHECKING:
    from punt_lux.display.connection.arrivals import Arrival
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.wire.model import Message, RemoteEventHandlerInvocation

__all__ = ["Handoff"]


@final
class Handoff:
    """What the render thread reads from, and writes to, the connection thread.

    It drains the inbox at the top of each frame and posts replies and
    interactions to the outbox. It never touches a socket: every value that names a
    client carries the client's generation. ``log`` is the one thread-safe record
    both threads write errors and events into.
    """

    _inbox: Inbox
    _outbox: Outbox
    _log: DisplayLog
    __slots__ = ("_inbox", "_log", "_outbox")

    def __new__(cls, inbox: Inbox, outbox: Outbox, log: DisplayLog) -> Self:
        self = super().__new__(cls)
        self._inbox = inbox
        self._outbox = outbox
        self._log = log
        return self

    @classmethod
    def detached(cls) -> Self:
        """Make a handoff with no connection thread behind it: nothing arrives.

        Replies and interactions posted to it wait in its outbox, unread.
        """
        return cls(Inbox(WakeGate()), Outbox(lambda: None), DisplayLog())

    @property
    def log(self) -> DisplayLog:
        """The display's record of recent events and errors."""
        return self._log

    @property
    def inbox(self) -> Inbox:
        """The queue the connection thread posts arrivals to."""
        return self._inbox

    @property
    def outbox(self) -> Outbox:
        """The queue this side posts replies and interactions to."""
        return self._outbox

    def drain(self) -> tuple[Arrival, ...]:
        """Take every arrival posted so far, in order."""
        return self._inbox.drain()

    def reply(self, generation: ClientGeneration, message: Message) -> None:
        """Answer the client ``generation``; dropped if it has left."""
        self._outbox.post(Reply(generation, message))

    def offer(
        self, key: int, hub_token: str | None, event: RemoteEventHandlerInvocation
    ) -> None:
        """Offer one interaction to the Hub that ``hub_token`` names."""
        self._outbox.post(Interaction(key, hub_token, event))
