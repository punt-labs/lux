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

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def numbered(actions: Iterable[MenuAction]) -> list[MenuAction]:
        """Return *actions* in label order, equal labels numbered by arrival."""
        held: set[str] = set()
        out: list[MenuAction] = []
        for action in sorted(actions, key=attrgetter("label")):
            label = MenuName.unheld(action.label, held).label
            held.add(label)
            out.append(action.model_copy(update={"label": label}))
        return sorted(out, key=attrgetter("label"))
