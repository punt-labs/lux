"""ProjectTitles: the title each listed project shows, its number held while listed."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.distinct_text import DistinctText

if TYPE_CHECKING:
    from punt_lux.display.menus.project_ref import ProjectGroup
    from punt_lux.display.replica.hub_ordinal import HubOrdinal
    from punt_lux.display.replica.project_base import ProjectBase

logger = logging.getLogger(__name__)

__all__ = ["ProjectTitles"]


@final
class ProjectTitles:
    """Gives each project a number when it is first listed, and keeps it.

    A project is told apart from the others by its declared identity, never by
    the text it shows. When it first appears it takes the lowest number that makes
    its name read unlike every name held, across every machine: ``lux``,
    ``lux (2)``. That number is the same for as long as the project stays listed,
    whatever Hub, machine or relay of it comes or goes, and nothing is ever
    promoted to a freed plain name. A project that leaves and returns is a
    newcomer again, and so is one whose own Hubs all stop sending the base it
    holds: its title follows the base they send now.

    The machine's name is not part of the number. A title leads with its machine
    (``mac :: lux``) exactly while two or more machines are listed.
    """

    _held: dict[ProjectGroup, tuple[str, int]]
    __slots__ = ("_held",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._held = {}
        return self

    def refresh(
        self,
        listed: dict[ProjectGroup, ProjectBase],
        ordinals: dict[ProjectGroup, HubOrdinal],
    ) -> dict[ProjectGroup, str]:
        """Return every listed project's title, giving each newcomer its number.

        *listed* maps each project to its machine and base, oldest first. A
        newcomer prefers the number its Hub gave it, from *ordinals*, so a Display
        that starts over agrees with the Hubs.
        """
        held = self._current(listed)
        self._log_renames(listed, held)
        self._held = self._numbered(listed, held, ordinals)
        return self._led(listed)

    def _current(
        self, listed: dict[ProjectGroup, ProjectBase]
    ) -> dict[ProjectGroup, tuple[str, int]]:
        """Return the numbers held by projects still listed under their base."""
        return {
            key: name
            for key, name in self._held.items()
            if self._is_current(listed, key)
        }

    def _led(self, listed: dict[ProjectGroup, ProjectBase]) -> dict[ProjectGroup, str]:
        """Return each project's title, led by its machine while two are listed."""
        named = len({p.host for p in listed.values()} - {""}) > 1
        return {
            key: self._lead(listed[key].host if named else "", self._held[key])
            for key in listed
        }

    @classmethod
    def _numbered(
        cls,
        listed: dict[ProjectGroup, ProjectBase],
        held: dict[ProjectGroup, tuple[str, int]],
        ordinals: dict[ProjectGroup, HubOrdinal],
    ) -> dict[ProjectGroup, tuple[str, int]]:
        """Return *held* with a number for each project in *listed* that has none."""
        occupied = cls._occupied(listed, held)
        newcomers = dict(
            sorted(
                ((k, p) for k, p in listed.items() if k not in held),
                key=lambda pair: ordinals[pair[0]].number,
            )
        )
        reserved = cls._occupied(
            newcomers, {key: (p.base, 1) for key, p in newcomers.items()}
        )
        numbered = dict(held)
        for key, project in newcomers.items():
            ordinal = cls._free(project, ordinals[key], occupied, reserved)
            occupied |= cls._forms(project.host, (project.base, ordinal))
            numbered[key] = (project.base, ordinal)
        return numbered

    @classmethod
    def _occupied(
        cls,
        listed: dict[ProjectGroup, ProjectBase],
        held: dict[ProjectGroup, tuple[str, int]],
    ) -> set[str]:
        """Return every way a held title reads, with its machine and without."""
        forms: set[str] = set()
        for key, name in held.items():
            forms |= cls._forms(listed[key].host, name)
        return forms

    def _log_renames(
        self,
        listed: dict[ProjectGroup, ProjectBase],
        held: dict[ProjectGroup, tuple[str, int]],
    ) -> None:
        """Say once for each listed project whose own Hubs now name it differently."""
        for key, (base, _) in self._held.items():
            if key in listed and key not in held:
                self._log_rename(listed[key], base)

    @classmethod
    def _free(
        cls,
        project: ProjectBase,
        hubs: HubOrdinal,
        occupied: set[str],
        reserved: set[str],
    ) -> int:
        """Return the first ordinal *hubs* offers whose title nobody else reads as.

        A title is read led or not. Number 1 is never held back by a later
        newcomer's literal title; every later number also avoids the titles the
        newcomers of this pass read as.
        """
        return next(
            ordinal
            for ordinal in hubs.candidates()
            if not (forms := cls._forms(project.host, (project.base, ordinal)))
            & occupied
            and (ordinal == 1 or not forms & reserved)
        )

    @staticmethod
    def _forms(host: str, name: tuple[str, int]) -> set[str]:
        """Return how *name* reads on screen, with its machine and without."""
        shown = DistinctText.shown(*name)
        forms = {shown, f"{host} :: {shown}"} if host else {shown}
        return set(map(DistinctText.visible, forms))

    def _is_current(
        self, listed: dict[ProjectGroup, ProjectBase], key: ProjectGroup
    ) -> bool:
        """Say whether *key* is listed and some Hub still sends the base it holds."""
        return key in listed and listed[key].is_sent(self._held[key][0])

    @staticmethod
    def _log_rename(project: ProjectBase, was: str) -> None:
        """Say once that a project's own Hubs now name it differently."""
        logger.info(
            "project on host %r is now called %r (was %r)",
            project.host,
            project.base,
            was,
        )

    @staticmethod
    def _lead(host: str, name: tuple[str, int]) -> str:
        """Return a numbered name led by its machine, when it has one."""
        shown = DistinctText.shown(*name)
        return f"{host} :: {shown}" if host else shown
