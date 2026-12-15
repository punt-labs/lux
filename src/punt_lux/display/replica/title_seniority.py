"""TitleSeniority: the titles the projects hold, oldest first, held while listed."""

from __future__ import annotations

from itertools import chain, count
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.display.menus.project_ref import ProjectGroup

__all__ = ["TitleSeniority"]

# What a project asked to be called and what it was given instead.
type _Seat = tuple[str, str]


@final
class TitleSeniority:
    """Who is older, and the number each project was given to tell it apart.

    Two projects whose titles would read the same on the bar are told apart by
    age: the older keeps the text it asked for and the younger is numbered. A
    number once given is held for as long as the project is listed and asks for
    the same text, whatever machines join or leave, so a held title never moves
    under the user. Only a project that now collides with an older one is
    numbered again.
    """

    _seats: dict[ProjectGroup, _Seat]
    __slots__ = ("_seats",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._seats = {}
        return self

    def titled(
        self,
        asked: dict[ProjectGroup, str],
        bases: dict[ProjectGroup, str],
        lead: Callable[[ProjectGroup], str],
    ) -> dict[ProjectGroup, str]:
        """Return each project's title: its lead, then the text it holds.

        *asked* is the text each wants, *bases* its name before any number, and
        *lead* what is shown before it (the machine, once several are named).
        """
        taken: set[str] = set()
        seats: dict[ProjectGroup, _Seat] = {}
        titles: dict[ProjectGroup, str] = {}
        for key in self._ordered(asked):
            held = self._seat(key, (asked[key], bases[key]), lead(key), taken)
            seats[key] = (asked[key], held)
            titles[key] = lead(key) + held
            taken.add(titles[key])
        self._seats = seats
        return titles

    def _ordered(self, asked: dict[ProjectGroup, str]) -> list[ProjectGroup]:
        """Return the listed projects, oldest first; a new one goes last."""
        kept = (key for key in self._seats if key in asked)
        return list(dict.fromkeys(chain(kept, asked)))

    def _seat(
        self,
        key: ProjectGroup,
        wants: tuple[str, str],
        lead: str,
        taken: set[str],
    ) -> str:
        """Return the text *key* holds: what it held if still free, else a number.

        *wants* is the text it asks for and its name before any number.
        """
        asked, base = wants
        was_asked, held = self._seats.get(key, (asked, asked))
        options = chain([held if was_asked == asked else asked], self._numbers(base))
        return next(option for option in options if lead + option not in taken)

    @staticmethod
    def _numbers(base: str) -> Iterator[str]:
        """Yield *base* numbered from 2: ``lux (2)``, ``lux (3)``, and on."""
        return (f"{base} ({n})" for n in count(2))
