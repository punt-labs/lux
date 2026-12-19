"""PeerIdentity -- who a client said it is, once it passed the identity gates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, final

if TYPE_CHECKING:
    from punt_lux.wire.model.identity import HubId

__all__ = ["PeerIdentity"]


@final
@dataclass(frozen=True, slots=True)
class PeerIdentity:
    """A client's declared kind, display name and Hub identity.

    ``connect_time`` is wall-clock seconds, for the list-clients report.
    """

    kind: Literal["hub", "test"]
    name: str
    hub: HubId
    connect_time: float

    @property
    def is_hub(self) -> bool:
        """Whether this peer is a Hub, not a same-host test probe."""
        return self.kind == "hub"

    def is_hub_declaring(self, hub: HubId) -> bool:
        """Whether this peer is a Hub declaring ``hub``."""
        return self.is_hub and self.hub == hub

    def is_hub_with_token(self, token: str) -> bool:
        """Whether this peer is a Hub whose wire token is ``token``."""
        return self.is_hub and self.hub.wire_token == token
