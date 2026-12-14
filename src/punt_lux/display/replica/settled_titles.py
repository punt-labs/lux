"""SettledTitles: the titles the Projects submenus held at one moment, unchangeable.

A menu read for painting carries the titles that went with it, so a newer arrival
cannot leave it looking up a submenu its titles no longer know.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.wire import WireMenu

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from punt_lux.wire.model.identity import HubId

__all__ = ["SettledTitles"]

# A submenu as one Hub sent it: which Hub, its title, and the machine it declared.
type TitleKey = tuple[HubId, str, str]


@final
class SettledTitles:
    """The numbered title of each Hub's submenu, as of one arrival."""

    _titles: Mapping[TitleKey, str]
    __slots__ = ("_titles",)

    def __new__(cls, titles: Mapping[TitleKey, str]) -> Self:
        self = super().__new__(cls)
        self._titles = dict(titles)
        return self

    def of(self, hub: HubId, top: WireMenu) -> Iterator[str]:
        """Yield the title of each submenu directly under *top*, in order.

        A submenu these titles never saw is a ``KeyError``: titles and menus are
        read together, so a miss means they were not.
        """
        for sub in top.entries:
            if isinstance(sub, WireMenu):
                yield self._titles[(hub, sub.label, sub.host)]
