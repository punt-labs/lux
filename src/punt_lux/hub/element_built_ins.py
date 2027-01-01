"""The handlers the Hub gives an element itself, whoever showed it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.path_clicks import OpenTerminalPath
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.path_interaction import PathClicked

if TYPE_CHECKING:
    from punt_lux.wire.model.element import Element as WireElement

__all__ = ["ElementBuiltIns"]


@final
class ElementBuiltIns:
    """Arm an element entering the store with what Lux itself answers."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def arm(self, element: WireElement) -> None:
        """Give a terminal its path opener, once."""
        if isinstance(element, TerminalElement) and not element.handler_count(
            PathClicked
        ):
            element.add_handler(PathClicked, OpenTerminalPath(element))
