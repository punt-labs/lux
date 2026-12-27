"""InterfaceFont -- the face and size the person chose for the interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.chosen_font import ChosenFont
from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.point_steps import PointSteps
from punt_lux.display.settings import INTERFACE_FACE, INTERFACE_SIZE

if TYPE_CHECKING:
    from punt_lux.display.settings import SettingsStore

__all__ = ["InterfaceFont"]


@final
class InterfaceFont(ChosenFont[InterfaceFace]):
    """Draw menus, tables, buttons and markdown in the face and size chosen."""

    TEXT: ClassVar[str] = "interface"
    __slots__ = ()

    @classmethod
    def from_store(cls, store: SettingsStore) -> Self:
        """Take both choices from ``store``."""
        size = PointSteps(store.choice(INTERFACE_SIZE), INTERFACE_SIZE)
        return cls(InterfaceFace, store.choice(INTERFACE_FACE), size)

    def _start(self) -> None:
        FontLoader.clear()

    def _wear(self, face: InterfaceFace) -> None:
        FontLoader.wear(face)

    def _resize(self, points: float) -> None:
        FontLoader.resize(points)
