"""What the render thread asks of the terminal link on the connection thread."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.wire.model.hub_id import HubId
    from punt_lux.wire.stream.frames import Frame

__all__ = [
    "HubTerminalRequest",
    "TerminalDropped",
    "TerminalEstablished",
    "TerminalReleased",
    "TerminalRequest",
    "TerminalSend",
    "TerminalWanted",
]


@final
@dataclass(frozen=True, slots=True)
class TerminalWanted:
    """The Display wants the daemon: dial it, and tag arrivals ``link_id``.

    ``has_replicas`` says a terminal is waiting on it; without one the link is
    kept only so the daemon hears the theme.
    """

    link_id: int
    has_replicas: bool = True


@final
@dataclass(frozen=True, slots=True)
class TerminalReleased:
    """No terminal element remains: flush queued input, then close the daemon socket."""


@final
@dataclass(frozen=True, slots=True)
class TerminalSend:
    """A frame for the terminal daemon; dropped while no socket to it is open."""

    frame: Frame


@final
@dataclass(frozen=True, slots=True)
class TerminalDropped:
    """The render thread found the daemon's stream unusable: close it and redial.

    ``reason`` is the daemon's refusal text when ``is_refusal`` and a protocol
    error otherwise; ``link_id`` tags the arrivals of the next dial.
    """

    link_id: int
    reason: str
    is_refusal: bool


@final
@dataclass(frozen=True, slots=True)
class TerminalEstablished:
    """The daemon accepted the hello: forget earlier failures."""


type TerminalRequest = (
    TerminalWanted
    | TerminalReleased
    | TerminalSend
    | TerminalDropped
    | TerminalEstablished
)
"""What the render thread asks of the connection thread's terminal link."""


@final
@dataclass(frozen=True, slots=True)
class HubTerminalRequest:
    """A request for the terminal link of one Hub."""

    hub: HubId
    request: TerminalRequest
