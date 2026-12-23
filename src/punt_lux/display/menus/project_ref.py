"""ProjectRef: which project a Projects submenu is, as its Hub declared it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.wire.model.top_menu import TopMenu

if TYPE_CHECKING:
    from punt_lux.wire.model.identity import HubId

__all__ = ["NO_PROJECT", "ProjectGroup", "ProjectRef"]

# The tag a Hub puts first on the identity of a checkout (``ProjectKey.identity``).
_CHECKOUT_TAG = "checkout\x1f"

# One project on the bar: its Hub (``None`` when every Hub's copy is the same
# project), its machine, and its identity.
type ProjectGroup = tuple[HubId | None, str, str]


@final
@dataclass(frozen=True, slots=True)
class ProjectRef:
    """The identity and unnumbered name a Hub declared for a submenu.

    A checkout is the same project whichever Hub on the machine relays it, and a
    host the same host, so their groups leave the Hub out. A headless client's
    session key means something only to its own Hub, so its group names the Hub. A
    Hub that declared nothing is read by the title it sent.
    """

    identity: str = ""
    base: str = ""

    def group(self, hub: HubId, host: str, label: str) -> ProjectGroup:
        """Return the project this is: shared across Hubs for a checkout or a host."""
        if not self.identity:
            return (hub, host, label)
        return (None if self.is_shared else hub, host, self.identity)

    @property
    def is_shared(self) -> bool:
        """Whether every Hub on a machine sends this one: a checkout or a host."""
        return self.is_host or self.identity.startswith(_CHECKOUT_TAG)

    @property
    def is_host(self) -> bool:
        """Whether this is a host submenu, which names its machine by its title."""
        return TopMenu.is_host_identity(self.identity)

    def base_or(self, label: str) -> str:
        """Return the name before any number, or *label* when none was declared."""
        return self.base or label


# What a Hub that declared no project sends.
NO_PROJECT = ProjectRef()
