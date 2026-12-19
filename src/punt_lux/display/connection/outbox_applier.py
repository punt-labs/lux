"""OutboxApplier -- carries out what the render thread posted to the outbox."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, assert_never, final

from punt_lux.display.connection.outbound import Interaction, Reply, Stop

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.frame_handler import FrameHandler
    from punt_lux.display.connection.outbound import Outbound
    from punt_lux.display.connection.outbox import Outbox
    from punt_lux.wire.model import Message

__all__ = ["OutboxApplier"]


@final
class OutboxApplier:
    """Turns each outbox value into a send to one client, or into a stop.

    A ``Reply`` goes to its generation; an ``Interaction`` goes to whichever
    client declared its Hub. A value for a client that has gone is dropped by
    ``send``. Nothing here catches: an exception ends the loop that called
    ``apply``.
    """

    _outbox: Outbox
    _handler: FrameHandler
    _send: Callable[[ClientGeneration, Message, float], None]
    __slots__ = ("_handler", "_outbox", "_send")

    def __new__(
        cls,
        *,
        outbox: Outbox,
        handler: FrameHandler,
        send: Callable[[ClientGeneration, Message, float], None],
    ) -> Self:
        self = super().__new__(cls)
        self._outbox = outbox
        self._handler = handler
        self._send = send
        return self

    def apply(self, now: float) -> bool:
        """Carry out everything posted; return whether ``Stop`` was among it."""
        is_stopping = False
        for item in self._outbox.drain():
            is_stopping |= self._apply_one(item, now)
        return is_stopping

    def _apply_one(self, item: Outbound, now: float) -> bool:
        match item:
            case Reply(generation=generation, message=message):
                self._send(generation, message, now)
            case Interaction(hub_token=token, event=event):
                self._deliver(token, event, now)
            case Stop():
                return True
            case _:
                assert_never(item)
        return False

    def _deliver(self, token: str | None, event: Message, now: float) -> None:
        generation = None if token is None else self._handler.generation_for_hub(token)
        if generation is not None:
            self._send(generation, event, now)
