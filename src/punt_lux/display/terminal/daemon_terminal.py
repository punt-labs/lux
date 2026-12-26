"""DaemonTerminal -- a frame that is a terminal of this host's terminal daemon."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.id_separator import ID_SEPARATOR

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame

__all__ = ["DaemonTerminal"]


@final
@dataclass(frozen=True, slots=True)
class DaemonTerminal:
    """The session a terminal window shows, and the label it shows it under.

    The terminal daemon's helper names each window it opens ``terminal-<id>``.
    A terminal in any other frame is named by whoever sent that frame.
    """

    _PREFIX: ClassVar[str] = "terminal-"

    session: str
    label: str

    @classmethod
    def of(cls, frame: Frame) -> Self | None:  # PY-TS-14 OK: most frames are not one
        """Return the terminal ``frame`` is the daemon's window of, if it is one."""
        here = LocalHost.name().casefold().split(".")[0]
        if frame.hub.hostname.casefold().split(".")[0] != here:
            return None
        # The Hub keys a frame by its owner's connection and the sender's own id.
        window = frame.frame_id.rpartition(ID_SEPARATOR)[2]
        walk = SceneTreeWalk()
        for scene in frame.scenes.values():
            for session in walk.terminal_sessions(scene.elements):
                if window == cls._PREFIX + session:
                    return cls(session, AddressRendering.last_part(frame))
        return None
