"""ProjectBases: each project's name before any number, as its Hubs declare it."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.hub_ordinal import HubOrdinal
from punt_lux.display.replica.project_base import ProjectBase

if TYPE_CHECKING:
    from punt_lux.display.menus.project_ref import ProjectGroup
    from punt_lux.display.menus.wire import WireMenu
    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)

__all__ = ["ProjectBases"]


@final
class ProjectBases:
    """Each project's machine and base; when Hubs disagree the oldest Hub's wins.

    A Hub that names a project's base differently from an older one is warned
    about once, so a disagreement is never silent. The warning is remembered only
    while the Hub keeps sending that project.
    """

    _warned: set[tuple[HubId, ProjectGroup, str]]
    __slots__ = ("_warned",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._warned = set()
        return self

    def declared(
        self, nested: list[tuple[HubId, WireMenu]]
    ) -> dict[ProjectGroup, ProjectBase]:
        """Return each project's machine and bases, in the order Hubs arrived."""
        declared: dict[ProjectGroup, ProjectBase] = {}
        sent: set[tuple[HubId, ProjectGroup, str]] = set()
        for hub, sub in nested:
            key = sub.project(hub)
            sent.add((hub, key, sub.base))
            kept = declared.setdefault(key, ProjectBase(sub.host, sub.base))
            kept.sent(sub.base)
            if kept.base != sub.base:
                self._warn(hub, key, kept, sub.base)
        self._warned &= sent
        return declared

    @staticmethod
    def ordinals(
        nested: list[tuple[HubId, WireMenu]],
    ) -> dict[ProjectGroup, HubOrdinal]:
        """Return the number the oldest Hub that sent each project gave it."""
        ordinals: dict[ProjectGroup, HubOrdinal] = {}
        for hub, sub in nested:
            ordinals.setdefault(sub.project(hub), HubOrdinal(sub.label, sub.base))
        return ordinals

    def _warn(
        self, hub: HubId, key: ProjectGroup, kept: ProjectBase, ignored: str
    ) -> None:
        """Warn once that *hub* names a base differently from an older Hub.

        Names the machine and both bases, never the project's identity: a
        checkout's identity holds its path on disk.
        """
        if (hub, key, ignored) in self._warned:
            return
        self._warned.add((hub, key, ignored))
        logger.warning(
            "Hub %r names a project on host %r %r where an older Hub named it %r;"
            " the older base is kept",
            hub,
            kept.host,
            ignored,
            kept.base,
        )

    def forget(self, hub: HubId) -> None:
        """Let go of a departed Hub's warnings."""
        self._warned = {warned for warned in self._warned if warned[0] != hub}
