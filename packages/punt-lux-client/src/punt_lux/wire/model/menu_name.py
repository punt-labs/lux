"""What a client's menu name is, and how a set of them stays readable.

What the menu prints is one string, ``lux`` or ``lux (2)``, but it is made of two
things that behave differently. The base is what the client *is* called -- the
repository it works in, or what it calls itself. The ordinal exists only to
separate clients that read the same way. :class:`MenuName` is that pair;
:class:`MenuNames` is every name held at once. A name is held until its holder
goes or is given another base: either frees the number, a newcomer takes the
lowest free one, and nobody else is renamed to a freed plain name.

Nothing here knows what a holder is beyond something to key names by. Who is
still connected, and when a holder has gone, belong to
:class:`~punt_lux.hub.client_roster.ClientRoster` and the registry above
it -- this only keeps the names it is told to keep.
"""

from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Container, Iterable, Mapping, Set

__all__ = ["MenuName", "MenuNames"]

# The ordinal the first client of a name holds, and the one that prints bare.
_FIRST = 1


@final
class MenuName:
    """One client's menu name: the base it reads as, and which of that name it is."""

    _base: str
    _ordinal: int
    __slots__ = ("_base", "_ordinal")

    def __new__(cls, base: str, ordinal: int = _FIRST) -> Self:
        self = super().__new__(cls)
        self._base = base
        self._ordinal = ordinal
        return self

    @classmethod
    def unheld(cls, base: str, held: Container[str]) -> Self:
        """Return the lowest name for *base* whose label nothing in *held* carries.

        The first client of a name takes the base itself; each one after it takes
        the lowest number still free, so a number freed by a departure is reused
        rather than skipped past.
        """
        return next(
            name for n in count(_FIRST) if (name := cls(base, n)).label not in held
        )

    @property
    def base(self) -> str:
        """What this name is a number of: the text before any ordinal."""
        return self._base

    @property
    def label(self) -> str:
        """What the menu prints — the base alone, or the base and its number."""
        if self._ordinal == _FIRST:
            return self._base
        return f"{self._base} ({self._ordinal})"

    def __repr__(self) -> str:
        """Show both parts, since a label alone hides which base a name is one of."""
        return f"MenuName({self._base!r}, {self._ordinal!r})"


@final
class MenuNames[H]:
    """The names held right now; a held name changes only on its holder's account.

    :meth:`take` hands out the lowest free name. :meth:`rebase` renames the one
    holder asked for when its base changes. :meth:`drop` frees a departed
    holder's name and moves nobody: with ``lux``, ``lux (2)`` and ``lux (3)`` held
    and ``lux`` dropped, ``lux (2)`` and ``lux (3)`` stay as they are, and the next
    ``lux`` to arrive takes the free ``lux``.
    """

    _names: dict[H, MenuName]
    __slots__ = ("_names",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._names = {}
        return self

    def take(self, holder: H, base: str, reserved: Set[str] = frozenset()) -> None:
        """Give *holder* the lowest free name for *base*, unless it holds one already.

        A holder's name is its own for as long as it keeps it, so this never
        renames anybody: taking is the one operation that adds a holder. *reserved* are
        labels the holders still to be named arrived with; a number never lands
        on one, so a client's own ``lux (2)`` is not taken by the second ``lux``.
        A label already held is never reserved against its holder: a base equal
        to it is numbered.
        """
        if holder not in self._names:
            avoid = self._labels() | (reserved - {base})
            self._names[holder] = MenuName.unheld(base, avoid)

    def rebase(self, holder: H, base: str) -> None:
        """Rename *holder* to the lowest free name for *base*; move nobody else.

        Nothing happens when *base* is the one already held, so a number is never
        reassigned by repeating it. A holder with no name is given none: adding
        one is :meth:`take`'s work.
        """
        held = self._names.get(holder)
        if held is None or held.base == base:
            return
        others = self._labels() - {held.label}
        self._names[holder] = MenuName.unheld(base, others)

    def sync(self, wanted: Mapping[H, str]) -> dict[H, str]:
        """Make the holders exactly *wanted* and return each one's label.

        This is the one numbering rule. A holder is never renamed while it is
        wanted under the same base. One that is not wanted frees its label. Among
        holders new to this call, every base is reserved as it arrived before any
        duplicate is numbered. A new base that collides with a label a holder
        already holds is numbered like any duplicate.
        """
        self.drop(self._unwanted(wanted))
        reserved = set(wanted.values())
        for holder, base in wanted.items():
            self.take(holder, base, reserved)
        return {holder: self._names[holder].label for holder in wanted}

    def _unwanted(self, wanted: Mapping[H, str]) -> list[H]:
        """Return the holders *wanted* no longer asks for under the base they hold."""
        return [h for h, name in self._names.items() if wanted.get(h) != name.base]

    def drop(self, holders: Iterable[H]) -> None:
        """Take back what *holders* held; nobody else changes.

        A holder that held no name is no error -- the caller may be removing
        something that was never named.
        """
        for holder in holders:
            self._names.pop(holder, None)

    def bases(self) -> dict[H, str]:
        """Read what each holder is a number of, without any number."""
        return {holder: name.base for holder, name in self._names.items()}

    def labels(self) -> dict[H, str]:
        """Read the current label assignments."""
        return {holder: name.label for holder, name in self._names.items()}

    def _labels(self) -> set[str]:
        """Every label held right now — what a new or falling-back name must miss."""
        return {name.label for name in self._names.values()}
