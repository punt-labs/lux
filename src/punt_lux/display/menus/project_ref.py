"""ProjectRef: which project a Projects submenu is, as its Hub declared it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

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

    A checkout is the same project whichever Hub on the machine relays it, so its
    group leaves the Hub out. A headless client's session key means something
    only to its own Hub, so its group names the Hub. A Hub that declared nothing
    is read by the title it sent.
    """

    identity: str = ""
    base: str = ""

    def group(self, hub: HubId, host: str, label: str) -> ProjectGroup:
        """Return the project this is: shared across Hubs only for a checkout."""
        if not self.identity:
            return (hub, host, label)
        shared = self.identity.startswith(_CHECKOUT_TAG)
        return (None if shared else hub, host, self.identity)

    def base_or(self, label: str) -> str:
        """Return the name before any number, or *label* when none was declared."""
        return self.base or label


# What a Hub that declared no project sends.
NO_PROJECT = ProjectRef()
