"""The roots the menu lists: the enabled checkouts and the opened folders."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.checkout import Checkout
from punt_lux.kernel.home_paths import LuxHome

from .browser_state import BrowserState
from .checkout_entry import CheckoutEntry
from .repository_browser import RepositoryBrowser
from .view_book import ViewBook

if TYPE_CHECKING:
    from punt_lux.kernel.enabled_checkouts import EnabledCheckouts

    from .remembered_view import RememberedView

__all__ = ["ListedRoots", "MenuRoots"]


@dataclass(frozen=True, slots=True)
class ListedRoots:
    """What the menu should list, as both sources stood at one reading."""

    entries: Mapping[str, CheckoutEntry]  # by scene id
    only_opened: frozenset[str]  # scenes listed only because they were opened
    unreadable: Mapping[str, OSError]  # scenes that cannot be told either way
    is_complete: bool  # False: an opened root may still be missing from entries


@final
class MenuRoots:
    """Combine the enabled checkouts with the folders opened by path."""

    _checkouts: EnabledCheckouts
    _book: ViewBook
    __slots__ = ("_book", "_checkouts")

    def __new__(cls, checkouts: EnabledCheckouts, home: LuxHome) -> Self:
        """Read the enabled ``checkouts``, and the opened roots kept under ``home``."""
        self = super().__new__(cls)
        self._checkouts = checkouts
        self._book = ViewBook(BrowserState(home))
        return self

    def view_of(self, root: Path) -> RememberedView:
        """Return the one remembered view of ``root``."""
        return self._book.of(root)

    def read(self, opening: frozenset[Path] = frozenset()) -> ListedRoots:
        """Read the listed roots, counting ``opening`` as opened already.

        Raises:
            OSError: The list of checkouts cannot be read.
        """
        roll = self._checkouts.current()
        opened = self._book.opened() | opening
        listed = {checkout.root for checkout in roll.known}
        extra = (Checkout(root) for root in sorted(opened - listed))
        scene = RepositoryBrowser.scene_id_for
        return ListedRoots(
            entries={
                scene(entry.root): entry
                for entry in CheckoutEntry.naming((*roll.known, *extra))
            },
            only_opened=frozenset(map(scene, opened - listed)),
            unreadable={
                scene(found.checkout.root): found.error for found in roll.unreadable
            },
            is_complete=self._book.is_complete,
        )
