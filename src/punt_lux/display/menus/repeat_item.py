"""RepeatItem -- a menu line whose click leaves the menu open for another."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.keys.hub_item_chords import HubItemChords
    from punt_lux.display.keys.key_map import MenuBinding
    from punt_lux.display.menus.entries import MenuItem

__all__ = ["RepeatItem"]


@final
class RepeatItem:
    """A step the person may take several times, judging the result each time."""

    _item: MenuItem
    __slots__ = ("_item",)

    def __new__(cls, item: MenuItem) -> Self:
        self = super().__new__(cls)
        self._item = item
        return self

    def items(self) -> Iterator[MenuItem]:
        """Yield the line."""
        yield self._item

    def bindings(self) -> Iterator[MenuBinding]:
        """Yield the line's shortcut, when it has one."""
        return self._item.bindings()

    def rekeyed(self, chords: HubItemChords, /) -> Self:
        """Return this step showing the chord ``chords`` gives it."""
        return type(self)(self._item.rekeyed(chords))

    def render(self, imgui: Any) -> bool:
        """Draw the line and run its action when clicked, keeping the menu open.

        Returns False whatever was clicked, so a panel holding it stays open too.
        """
        imgui.push_item_flag(imgui.ItemFlags_.auto_close_popups.value, enabled=False)
        try:
            self._item.render(imgui)
        finally:
            imgui.pop_item_flag()
        return False
