"""FramePort -- what the tile layout needs to know of, and ask of, a frame."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.terminal.daemon_terminal import DaemonTerminal
    from punt_lux.display.tiling.place_memory import PlaceMemory
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey
    from punt_lux.wire.stream.rename_request import RenameAnswer

__all__ = ["FramePort"]


@runtime_checkable
class PlacementSink(Protocol):
    """A connected frame provider that also reports assignments."""

    def reconcile(self, memory: PlaceMemory) -> None:
        """Publish the current decisions."""

    def initial_room(self, frame: HubScopedKey) -> str | None:
        """Return the Hub's creation-time assignment for an arriving window."""

    def generation(self, frame: HubScopedKey) -> FrameGeneration:
        """Identify the showing that arrived."""
        ...

    def restore(self, frame: HubScopedKey) -> None:
        """Restore saved visibility without issuing a user raise."""


class FramePort(Protocol):
    """The frames behind the layout's keys: their keyboard needs and end actions."""

    def accepts_keys(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` takes typed keys."""
        ...

    def can_end(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` declares an end action."""
        ...

    def holds_terminal(self, frame: HubScopedKey) -> bool:
        """Return whether the frame shows a terminal, which the person opened."""
        ...

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame``'s sender declared it floating."""
        ...

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        """Return the frames showing the terminal ``frame`` was sent from."""
        ...

    def terminal_of(
        self, frame: HubScopedKey
    ) -> DaemonTerminal | None:  # PY-TS-14 OK: most frames are not a terminal
        """Return the daemon terminal ``frame`` is the window of, if it is one."""
        ...

    def rename(
        self,
        terminal: HubScopedKey,
        label: str,
        answer: Callable[[RenameAnswer], None],
    ) -> None:
        """Ask the owning Hub's terminal daemon to name ``terminal``."""
        ...

    def retitle(self, frame: HubScopedKey, title: str) -> None:
        """Show ``frame`` under ``title`` from now."""
        ...

    def end(self, frame: HubScopedKey) -> None:
        """Ask the frame's owner to end it."""
        ...

    def dock(self, frame: HubScopedKey) -> None:
        """Put ``frame`` away in the dock."""
        ...
