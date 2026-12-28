"""HubSeats -- which Hub process is a restart of which."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.identity import HubId

__all__ = ["HubSeats"]


@final
class HubSeats:
    """The seat each Hub process declared when it connected."""

    _seats: dict[HubId, str]
    __slots__ = ("_seats",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._seats = {}
        return self

    def note(self, hub: HubId, seat: str) -> None:
        """Remember the seat ``hub`` declared; ``""`` declares none."""
        self._seats[hub] = seat

    def is_restart(self, earlier: HubId, hub: HubId) -> bool:
        """Return whether ``hub`` is a later process of the Hub ``earlier`` was.

        Never on host name alone: an undeclared seat matches nothing.
        """
        seat = self._seats.get(hub, "")
        return (
            bool(seat)
            and earlier != hub
            and earlier.hostname == hub.hostname
            and self._seats.get(earlier) == seat
        )
