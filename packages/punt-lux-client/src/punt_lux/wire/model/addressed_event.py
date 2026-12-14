"""``AddressedEvent`` — a wire event the Display addresses to one Hub."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from punt_lux.wire.model.wire_event import WireEvent

__all__ = ["AddressedEvent"]


@runtime_checkable
class AddressedEvent(WireEvent, Protocol):
    """A ``WireEvent`` the Display addresses to one Hub and scene as it sends it.

    Two Hubs can hold the same scene and element ids, so an event that cannot be
    told apart by its ids names the Hub it is for. The scene it carries is the
    one its element lives in, not the one that happens to be painting.
    """

    @property
    def hub_token(self) -> str:
        """Return the wire token of the Hub the event is addressed to."""
        ...
