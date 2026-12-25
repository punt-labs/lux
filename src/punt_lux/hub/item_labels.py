"""ItemLabels: the order and numbering of the commands inside one project's submenu.

Leading commands come first, and commands sort by label. Two that read the same
are told apart with a number,
``Notes`` then ``Notes (2)``, and a command keeps its number for as long as it is
listed: a later command never takes a label an earlier one holds, and one that
leaves frees its label without renaming the rest (DES-064, DES-103).
"""

from __future__ import annotations

from functools import partial
from operator import attrgetter
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from punt_lux.wire.model.menu_models import MenuAction

__all__ = ["ItemLabels"]

# Leading commands first, then by label.
_PLACE = attrgetter("trailing", "label")


@final
class ItemLabels:
    """The labels one submenu's commands hold, kept from one read to the next."""

    _names: MenuNames[str]
    __slots__ = ("_names",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._names = MenuNames()
        return self

    def numbered(self, actions: Iterable[MenuAction]) -> list[MenuAction]:
        """Return *actions* leading first, then by label, equal labels numbered.

        A command is known by its id: the one that held ``Notes`` last read holds
        it again, whatever else registered or left in between.
        """
        listed = list(actions)
        labels = self._names.sync(self._bases(listed))
        return sorted(map(partial(self._relabelled, labels), listed), key=_PLACE)

    @staticmethod
    def _bases(actions: list[MenuAction]) -> dict[str, str]:
        """Return each command's label as it registered, by its id."""
        return {action.id: action.label for action in actions}

    @staticmethod
    def _relabelled(labels: Mapping[str, str], action: MenuAction) -> MenuAction:
        """Return *action* under the label it holds."""
        return action.model_copy(update={"label": labels[action.id]})
