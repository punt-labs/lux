"""TitleSeniority: which project is older, and so who keeps a plain title."""

from __future__ import annotations

from itertools import chain, count
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.display.menus.project_ref import ProjectGroup

__all__ = ["TitleSeniority"]


@final
class TitleSeniority:
    """The listed projects, oldest first, remembered from one arrival to the next.

    Two projects whose titles would read the same are told apart by age: the
    oldest keeps the plain text and a later one is numbered. Age follows the
    project, never its text, so a machine joining or leaving changes the
    prefixes but no project's place in the line.
    """

    _order: dict[ProjectGroup, None]
    __slots__ = ("_order",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._order = {}
        return self

    def listed(self, keys: dict[ProjectGroup, str]) -> None:
        """Keep the projects still in *keys* in their order; a new one goes last."""
        kept = (key for key in self._order if key in keys)
        self._order = dict.fromkeys(chain(kept, keys))

    def distinct(self, titles: dict[ProjectGroup, str]) -> dict[ProjectGroup, str]:
        """Return *titles* with any two that read the same numbered, oldest first."""
        taken: set[str] = set()
        visible: dict[ProjectGroup, str] = {}
        for key in self._order:
            visible[key] = self._free(titles[key], taken)
            taken.add(visible[key])
        return visible

    @staticmethod
    def _free(text: str, taken: set[str]) -> str:
        """Return *text*, or the first ``text (n)`` that is not taken."""
        options = chain([text], (f"{text} ({n})" for n in count(2)))
        return next(option for option in options if option not in taken)
