"""The values the render thread hands the connection thread, as a closed union."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.display.connection.link_requests import (
    TerminalDropped,
    TerminalEstablished,
    TerminalReleased,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.connection.screenshot_captured import ScreenshotCaptured

if TYPE_CHECKING:
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.wire.model import Message, RemoteEventHandlerInvocation

__all__ = ["Interaction", "Outbound", "Reply", "Stop"]


@final
@dataclass(frozen=True, slots=True)
class Reply:
    """An answer for the client of ``generation``; dropped if that client is gone."""

    generation: ClientGeneration
    message: Message


@final
@dataclass(frozen=True, slots=True)
class Interaction:
    """A click for the Hub that declared ``hub_token``; ``key`` names it in reports."""

    key: int
    hub_token: str | None  # None: the event came from no scene and no menu
    event: RemoteEventHandlerInvocation


@final
@dataclass(frozen=True, slots=True)
class Stop:
    """End the connection loop."""


type Outbound = (
    Reply
    | Interaction
    | Stop
    | ScreenshotCaptured
    | TerminalWanted
    | TerminalReleased
    | TerminalSend
    | TerminalDropped
    | TerminalEstablished
)
