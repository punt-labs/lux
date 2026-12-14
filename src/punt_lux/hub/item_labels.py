"""ItemLabels: the order and numbering of the commands inside one project's submenu.

Commands sort by label. Two that read the same are told apart with a number in
the order their sessions connected, ``Beads`` then ``Beads (2)`` (DES-064's rule
that a number never swaps, DES-103).
"""

from __future__ import annotations

from operator import attrgetter
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.menu_name import MenuName

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.menu_models import MenuAction

__all__ = ["ItemLabels"]


@final
class ItemLabels:
    """Number the commands of one submenu that would otherwise read the same."""

    _held: set[str]
    _seen: set[str]
    __slots__ = ("_held", "_seen")

    def __new__(cls, sent: Iterable[str]) -> Self:
        self = super().__new__(cls)
        # Every label as it was sent is taken before any duplicate is numbered, so
        # a numbered duplicate can never land on a label a client registered.
        self._held = set(sent)
        self._seen = set()
        return self

    @classmethod
    def numbered(cls, actions: Iterable[MenuAction]) -> list[MenuAction]:
        """Return *actions* in label order, equal labels numbered by arrival."""
        ordered = sorted(actions, key=attrgetter("label"))
        labels = cls(action.label for action in ordered)
        return sorted(map(labels._one, ordered), key=attrgetter("label"))

    def _one(self, action: MenuAction) -> MenuAction:
        """Return *action*, renumbered if an earlier one already read the same."""
        if action.label not in self._seen:
            self._seen.add(action.label)
            return action
        label = MenuName.unheld(action.label, self._held).label
        self._held.add(label)
        self._seen.add(label)
        return action.model_copy(update={"label": label})
