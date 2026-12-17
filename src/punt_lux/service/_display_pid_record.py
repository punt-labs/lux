"""DisplayPidRecord -- the Display's own record of which process it is."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.service.display_paths import DisplayPaths

__all__ = ["DisplayPidRecord"]


@final
class DisplayPidRecord:
    """The Display is the process that owns its socket, never a name match."""

    __slots__ = ("_paths",)
    _paths: DisplayPaths

    def __new__(cls, paths: DisplayPaths) -> Self:
        """Read the Display's pid through the socket owner of ``paths``."""
        self = super().__new__(cls)
        self._paths = paths
        return self

    def recorded_pid(self) -> int | None:
        """Return the socket owner's pid, or ``None`` when no owner answers."""
        return self._paths.peer_pid()

    def source(self) -> str:
        """Name the socket whose owner is the Display."""
        return f"owner of socket {self._paths.socket_path}"
