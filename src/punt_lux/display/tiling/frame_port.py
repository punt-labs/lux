"""FramePort -- what the tile layout needs to know of, and ask of, a frame."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FramePort"]


class FramePort(Protocol):
    """The frames behind the layout's keys: their keyboard needs and end actions."""

    def accepts_keys(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` takes typed keys."""
        ...

    def can_end(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` declares an end action."""
        ...

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame``'s sender declared it floating."""
        ...

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        """Return the frames showing the terminal ``frame`` was sent from."""
        ...

    def end(self, frame: HubScopedKey) -> None:
        """Ask the frame's owner to end it."""
        ...

    def dock(self, frame: HubScopedKey) -> None:
        """Put ``frame`` away in the dock."""
        ...
