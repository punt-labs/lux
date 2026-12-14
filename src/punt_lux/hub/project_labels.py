"""ProjectLabels: the titles of the Projects submenus (DES-103).

A title is the project's name, numbered against another project of the same
name on the same machine: ``lux``, ``lux (2)``. Which machine a submenu is on is
the submenu's own host field, not part of its title; the Display names the
machine once more than one is connected. Session names are not used here, so a
checkout is ``lux`` however many sessions work in it.

A project keeps its title for as long as it is listed, so a session leaving one
checkout never swaps the numbers of two others.
"""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from punt_lux.hub.named_sessions import NamedGroup
    from punt_lux.hub.project_key import ProjectKey

__all__ = ["ProjectLabels"]


@final
class ProjectLabels:
    """The titles the live projects hold, kept from one read to the next."""

    _by_host: dict[str, MenuNames[ProjectKey]]
    __slots__ = ("_by_host",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._by_host = {}
        return self

    def of(self, groups: list[NamedGroup]) -> list[str]:
        """Return one title per group, numbered within its machine."""
        wanted = self._wanted(groups)
        # A machine with no project left is forgotten, so its numbers are freed.
        self._by_host = dict(map(self._kept, wanted))
        held = self._synced(wanted)
        return [held[group.host][group.key] for group in groups]

    def _synced(
        self, wanted: dict[str, dict[ProjectKey, str]]
    ) -> dict[str, dict[ProjectKey, str]]:
        """Return the titles each machine's projects hold after this read."""
        return {host: self._by_host[host].sync(names) for host, names in wanted.items()}

    @staticmethod
    def _wanted(groups: list[NamedGroup]) -> dict[str, dict[ProjectKey, str]]:
        """Return each machine's projects with the name each asks to be called."""
        wanted: defaultdict[str, dict[ProjectKey, str]] = defaultdict(dict)
        for group in groups:
            wanted[group.host][group.key] = group.project
        return wanted

    def _kept(self, host: str) -> tuple[str, MenuNames[ProjectKey]]:
        """Return *host* with the titles it already holds, or none yet."""
        return host, self._by_host.get(host) or MenuNames()
