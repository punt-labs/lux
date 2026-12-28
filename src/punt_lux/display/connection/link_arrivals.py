"""What the terminal link hands the render thread: a dial, daemon frames, a loss."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.wire.model.hub_id import HubId
    from punt_lux.wire.stream.frames import Frame

__all__ = [
    "HubTerminalArrival",
    "TerminalArrival",
    "TerminalDeparted",
    "TerminalDown",
    "TerminalFrames",
    "TerminalOffered",
    "TerminalUp",
]


@final
@dataclass(frozen=True, slots=True)
class TerminalUp:
    """The terminal daemon accepted a dial; ``link_id`` names the render's request."""

    link_id: int


@final
@dataclass(frozen=True, slots=True)
class TerminalFrames:
    """Decoded daemon frames, in order, read from the link ``link_id``."""

    link_id: int
    frames: tuple[Frame, ...]


@final
@dataclass(frozen=True, slots=True)
class TerminalDown:
    """The link ``link_id`` is gone; ``message`` says why, for each terminal."""

    link_id: int
    message: str


@final
@dataclass(frozen=True, slots=True)
class TerminalOffered:
    """The Hub opened a terminal connection; its daemon can hear the theme."""


@final
@dataclass(frozen=True, slots=True)
class TerminalDeparted:
    """The Hub has gone: it holds no connection here, for content or terminals."""


type TerminalArrival = (
    TerminalUp | TerminalFrames | TerminalDown | TerminalOffered | TerminalDeparted
)


@final
@dataclass(frozen=True, slots=True)
class HubTerminalArrival:
    """What one Hub's terminal link reports."""

    hub: HubId
    arrival: TerminalArrival
