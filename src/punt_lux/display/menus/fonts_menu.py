"""FontsMenu -- the Lux > Fonts submenu: which face, and how large."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.model import Submenu
from punt_lux.display.menus.repeat_item import RepeatItem

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.menus.entries import MenuEntry

__all__ = ["FontChoice", "FontsMenu", "OfferedFace"]


class OfferedFace(Protocol):
    """A typeface the menu can list."""

    @property
    def name(self) -> str:
        """The name that chooses it."""
        ...

    @property
    def title(self) -> str:
        """The name a person reads."""
        ...

    @property
    def is_installed(self) -> bool:
        """Whether this machine can draw it."""
        ...


class FontChoice(Protocol):
    """One text the person can restyle: its face and its size in points."""

    @property
    def faces(self) -> Sequence[OfferedFace]:
        """The faces on offer."""
        ...

    @property
    def face(self) -> str:
        """The name of the face chosen."""
        ...

    @property
    def points(self) -> float:
        """The size chosen."""
        ...

    @property
    def can_grow(self) -> bool:
        """Whether a larger size is allowed."""
        ...

    @property
    def can_shrink(self) -> bool:
        """Whether a smaller size is allowed."""
        ...

    @property
    def is_default_size(self) -> bool:
        """Whether the size is the default one."""
        ...

    def choose_face(self, name: str) -> None:
        """Take on the face called ``name``."""

    def grow(self) -> None:
        """Take on the next larger size."""

    def shrink(self) -> None:
        """Take on the next smaller size."""

    def reset(self) -> None:
        """Take on the default size."""


@final
class FontsMenu:
    """Build a face and a size submenu for the interface's text and the terminal's."""

    _interface: FontChoice
    _terminal: FontChoice
    __slots__ = ("_interface", "_terminal")

    def __new__(cls, interface: FontChoice, terminal: FontChoice) -> Self:
        self = super().__new__(cls)
        self._interface = interface
        self._terminal = terminal
        return self

    def section(self) -> Submenu:
        """Return the Fonts submenu, marking what is in force now."""
        return Submenu(
            "Fonts",
            [
                *self._entries("Interface", self._interface),
                MenuSeparator(),
                *self._entries("Terminal", self._terminal),
            ],
        )

    @classmethod
    def _entries(cls, title: str, font: FontChoice) -> list[Submenu]:
        """Return the two submenus that restyle the text called ``title``."""
        return [
            Submenu(title, [cls._face_item(font, face) for face in font.faces]),
            Submenu(f"{title} size", cls._size_entries(font)),
        ]

    @staticmethod
    def _face_item(font: FontChoice, face: OfferedFace) -> MenuItem:
        """Return one face, marked when in force and dim when not installed."""
        name = face.name
        return MenuItem(
            face.title,
            lambda: font.choose_face(name),
            checked=font.face == name,
            enabled=face.is_installed,
        )

    @staticmethod
    def _size_entries(font: FontChoice) -> list[MenuEntry]:
        """Return the size in force, then the steps from it."""
        return [
            MenuItem.caption(f"{font.points:g} pt"),
            RepeatItem(MenuItem("Larger", font.grow, enabled=font.can_grow)),
            RepeatItem(MenuItem("Smaller", font.shrink, enabled=font.can_shrink)),
            MenuSeparator(),
            RepeatItem(MenuItem("Reset", font.reset, enabled=not font.is_default_size)),
        ]
