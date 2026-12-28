"""OutboxApplier -- carries out what the render thread posted to the outbox."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, assert_never, final

from punt_lux.display.connection.delivery_report import (
    DeliveryReport,
    InteractionOutcome,
)
from punt_lux.display.connection.link_requests import (
    TerminalDropped,
    TerminalEstablished,
    TerminalReleased,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.connection.outbound import Interaction, Reply, Stop
from punt_lux.display.connection.screenshot_captured import ScreenshotCaptured

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.inbox import Inbox
    from punt_lux.display.connection.outbox import Outbox
    from punt_lux.display.connection.screenshot_encoder import ScreenshotEncoder
    from punt_lux.display.connection.terminal_link import TerminalLink
    from punt_lux.wire.model import Message

__all__ = ["OutboxApplier"]


@final
class OutboxApplier:
    """Carries out each outbox value.

    A value is a reply, an interaction offer, a stop, a captured screenshot, or a
    terminal-link request. A captured screenshot is encoded by the screenshot
    encoder's own worker, which posts the reply when the PNG is done.

    A ``Reply`` goes to its generation; a value for a client that has gone is
    dropped by ``send``. An ``Interaction`` is offered to whichever client declared
    its Hub, and what cannot be offered is reported at once: ``dropped`` when it
    names no Hub, ``deferred`` when no live client declares the Hub, and whatever
    ``offer`` answers when the client's buffer is full. An offer that is accepted is
    reported later, when its bytes have left. Nothing here catches: an exception
    ends the loop that called ``apply``.
    """

    _outbox: Outbox
    _inbox: Inbox
    _send: Callable[[ClientGeneration, Message, float], None]
    _offer: Callable[[Interaction, float], tuple[InteractionOutcome, ...]]
    _terminal: TerminalLink
    _screenshots: ScreenshotEncoder
    __slots__ = ("_inbox", "_offer", "_outbox", "_screenshots", "_send", "_terminal")

    def __new__(
        cls,
        *,
        outbox: Outbox,
        inbox: Inbox,
        send: Callable[[ClientGeneration, Message, float], None],
        offer: Callable[[Interaction, float], tuple[InteractionOutcome, ...]],
        terminal: TerminalLink,
        screenshots: ScreenshotEncoder,
    ) -> Self:
        self = super().__new__(cls)
        self._outbox = outbox
        self._inbox = inbox
        self._send = send
        self._offer = offer
        self._terminal = terminal
        self._screenshots = screenshots
        return self

    def apply(self, now: float) -> bool:
        """Carry out everything posted; return whether ``Stop`` was among it."""
        is_stopping = False
        outcomes: list[InteractionOutcome] = []
        for item in self._outbox.drain():
            if isinstance(
                item,
                TerminalWanted
                | TerminalReleased
                | TerminalSend
                | TerminalDropped
                | TerminalEstablished,
            ):
                self._terminal.apply(item)
            elif isinstance(item, ScreenshotCaptured):
                self._screenshots.submit(item)
            else:
                is_stopping |= self._apply_one(item, now, outcomes)
        if outcomes:
            self._inbox.post(DeliveryReport(tuple(outcomes)))
        return is_stopping

    def _apply_one(
        self,
        item: Reply | Interaction | Stop,
        now: float,
        outcomes: list[InteractionOutcome],
    ) -> bool:
        match item:
            case Reply(generation=generation, message=message):
                self._send(generation, message, now)
            case Interaction():
                outcomes.extend(self._offer(item, now))
            case Stop():
                return True
            case _:
                assert_never(item)
        return False
