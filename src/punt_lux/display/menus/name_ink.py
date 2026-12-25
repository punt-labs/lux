"""NameInk -- what colours a menu's own name on the surface that draws it."""

from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING, Protocol, Self, final

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

__all__ = ["NameInk", "PlainInk"]


class NameInk(Protocol):
    """A surface's say over the colour of each menu name."""

    def over(self, label: str, imgui_id: str) -> AbstractContextManager[object]:
        """Return what to draw the name ``label``, known as ``imgui_id``, inside."""
        ...


@final
class PlainInk:
    """Draw every name in whatever the style already says."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def over(self, label: str, imgui_id: str) -> AbstractContextManager[object]:
        """Change nothing."""
        del label, imgui_id
        return nullcontext()
