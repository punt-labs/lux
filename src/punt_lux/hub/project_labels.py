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

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.host_menu_names import HostMenuNames

if TYPE_CHECKING:
    from punt_lux.hub.named_sessions import NamedGroup
    from punt_lux.hub.project_key import ProjectKey

__all__ = ["ProjectLabels"]


@final
class ProjectLabels:
    """The titles the live projects hold, kept from one read to the next."""

    _names: HostMenuNames[ProjectKey]
    __slots__ = ("_names",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._names = HostMenuNames()
        return self

    def of(self, groups: list[NamedGroup]) -> list[str]:
        """Return one title per group, numbered within its machine."""
        labels = self._names.sync(self._wanted(groups))
        return [labels[group.key] for group in groups]

    @staticmethod
    def _wanted(groups: list[NamedGroup]) -> dict[ProjectKey, tuple[str, str]]:
        """Return each project with its machine and the name it asks to be called."""
        return {group.key: (group.host, group.project) for group in groups}
