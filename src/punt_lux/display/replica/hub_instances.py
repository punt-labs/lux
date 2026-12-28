"""HubInstances -- which Hub process is a restart of which."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.identity import HubId

__all__ = ["HubInstances"]


@final
class HubInstances:
    """The persistent instance ID each Hub process declared when it connected.

    The ID is only matched among peers the connect gates have admitted. It is
    not a credential and stands in for no authenticated ownership.
    """

    _ids: dict[HubId, str]
    __slots__ = ("_ids",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._ids = {}
        return self

    def note(self, hub: HubId, instance_id: str) -> None:
        """Remember the ID ``hub`` declared; ``""`` declares none."""
        self._ids[hub] = instance_id

    def is_restart(self, earlier: HubId, hub: HubId) -> bool:
        """Return whether ``hub`` is a later process of the Hub ``earlier`` was.

        Never on host name alone: an undeclared ID matches nothing.
        """
        instance_id = self._ids.get(hub, "")
        return (
            bool(instance_id)
            and earlier != hub
            and earlier.hostname == hub.hostname
            and self._ids.get(earlier) == instance_id
        )
