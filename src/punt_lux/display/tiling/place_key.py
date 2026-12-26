"""PlaceKey -- the name a frame's place is kept under while the frame is away."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["PlaceKey"]


@final
@dataclass(frozen=True, slots=True)
class PlaceKey:
    """A Hub's host name and a frame id.

    The Hub's process id is left out, so a restarted Hub's frames find their
    places.
    """

    host: str
    frame: str

    @classmethod
    def of(cls, key: HubScopedKey) -> Self:
        """Return the name ``key``'s place is kept under."""
        return cls(key.hub.hostname, key.local)

    def to_wire(self) -> list[str]:
        """Return the pair the layout file holds."""
        return [self.host, self.frame]

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Read what :meth:`to_wire` wrote.

        Raises:
            ValueError: ``raw`` is not a pair of strings.
        """
        match raw:
            case [str(host), str(frame)]:
                return cls(host, frame)
            case _:
                msg = f"not a frame's place: {raw!r}"
                raise ValueError(msg)
