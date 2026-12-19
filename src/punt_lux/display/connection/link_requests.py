"""What the render thread asks of the terminal link on the connection thread."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.wire.stream.frames import Frame

__all__ = [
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
    """Some terminal element needs the daemon: dial it, and tag arrivals ``link_id``."""

    link_id: int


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
