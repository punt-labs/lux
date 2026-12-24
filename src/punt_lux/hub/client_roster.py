"""ClientRoster — the names the menu calls the display's clients.

A client's menu name is what a person would call it: the repository it works in,
or, when it works in none, the friendly name it declares, else what it calls
itself. Two submenus that read the same way are told apart with a number, so the
second is ``lux (2)`` and the third ``lux (3)``.

Naming is per submenu, not per connection. Two applet connections in one Claude
Code session — two tools' own applets under the same process —
share a :class:`MenuGroupKey`, so they share one name and contribute one
submenu (DES-067). Every other kind is its own submenu, keyed by connection
id. The DES-064 collision-numbering still fires between two DIFFERENT sessions
in the same repo, which are still ``lux`` and ``lux (2)``.

The connection that first takes a name is the one whose re-declaration changes
it, so siblings sharing a name never rename each other.

A held number never changes while its submenu stays under one name: releasing a
group frees its number for the next newcomer and moves no survivor, because a
menu entry that renamed itself under the pointer would be worse than the gap it
leaves.

Departure is told to the roster, never inferred by it, and only through a
:class:`RosterRelease`. A release frees names, which changes the Projects
menu's labels, so it is presence and the presence writes' alone: the roster hands its
:class:`RosterRelease` away exactly once (:meth:`ClientRoster.take_release`), the
release is the only way to ask for the write (the roster does it, on state it
alone holds), and what the registry hands its readers is
a :class:`RosterNames`, which names and reads names but cannot release a
connection. Naming can rename: when the connection that first named a group has
declared another label, the group takes it and its old name is freed, while every
other group keeps its own. The roster holds no lock and needs none; the registry
owns it and calls it under its own lock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.hub.menu_group_key import MenuGroupKey
from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity

__all__ = ["ClientRoster", "RosterNames", "RosterRelease"]


class RosterNames(Protocol):
    """What a reader of the roster may do: name connections, and read the names held."""

    def names_for(
        self, identities: Mapping[ConnectionId, ClientIdentity]
    ) -> dict[ConnectionId, str]:
        """Return the menu name of every given connection, assigning the new ones."""
        ...

    def bases_for(
        self, identities: Mapping[ConnectionId, ClientIdentity]
    ) -> dict[ConnectionId, str]:
        """Return what each given connection's name is a number of."""
        ...


@final
class ClientRoster:
    """The menu name each live connection holds, numbered only across submenus."""

    _names: MenuNames[MenuGroupKey]
    _key_of: dict[ConnectionId, MenuGroupKey]
    _named_by: dict[MenuGroupKey, ConnectionId]
    _release_taken: bool
    __slots__ = ("_key_of", "_named_by", "_names", "_release_taken")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._names = MenuNames()
        self._key_of = {}
        self._named_by = {}
        self._release_taken = False
        return self

    def names_for(
        self, identities: Mapping[ConnectionId, ClientIdentity]
    ) -> dict[ConnectionId, str]:
        """Return the menu name of every given connection, assigning the new ones.

        A new connection is placed in its :class:`MenuGroupKey`, and a new group
        takes the lowest free name for its label. A held name stays until the
        connection that gave it declares another label. Applet siblings in one
        session share a group, so they return the same name (DES-067). Iteration
        order decides who gets the unnumbered name when several arrive together.
        """
        for connection_id, identity in identities.items():
            self._enrol(connection_id, identity)
        labels = self._names.labels()
        return {cid: labels[self._key_of[cid]] for cid in identities}

    def bases_for(
        self, identities: Mapping[ConnectionId, ClientIdentity]
    ) -> dict[ConnectionId, str]:
        """Return each connection's name without its number: ``lux``, not ``lux (2)``.

        Numbering across the roster is for frame titles; a submenu is numbered
        again within its machine, from this base.
        """
        for connection_id, identity in identities.items():
            self._enrol(connection_id, identity)
        bases = self._names.bases()
        return {cid: bases[self._key_of[cid]] for cid in identities}

    def held(self) -> dict[ConnectionId, str]:
        """Return the current assignments, including fallback names."""
        labels = self._names.labels()
        return {cid: labels[key] for cid, key in self._key_of.items()}

    def take_release(self) -> RosterRelease:
        """Hand over the one thing that can drop a connection, once.

        The release carries the roster's own drop and nothing of its state. Raises
        ``ValueError`` on a second ask, so no second holder can free
        names behind the presence writes.
        """
        if self._release_taken:
            msg = "the roster's release was already handed to the presence writes"
            raise ValueError(msg)
        self._release_taken = True
        return RosterRelease(self._release_departed)

    def _enrol(self, cid: ConnectionId, identity: ClientIdentity) -> None:
        """Place *cid* in its group and name the group, anew if its namer renamed."""
        key = MenuGroupKey.of(cid, identity)
        self._key_of.setdefault(cid, key)
        label = identity.menu_label
        namer = self._named_by.setdefault(key, cid)
        if namer == cid:
            self._names.rebase(key, label)
        self._names.take(key, label)

    def _release_departed(
        self, departed: Iterable[ConnectionId]
    ) -> frozenset[ConnectionId]:
        """Drop *departed* connections and free any group whose last member left.

        A group whose last connection departs frees its name for the next
        newcomer. Returns the survivors whose held name changed, so their windows
        can be retitled; a survivor's held name never changes while it stays.
        Releasing a connection the roster never named is no error.
        """
        before = self.held()
        freed = {
            k for cid in departed if (k := self._key_of.pop(cid, None)) is not None
        }
        unheld = freed - set(self._key_of.values())
        self._names.drop(unheld)
        for key in unheld:
            del self._named_by[key]
        # A name now held that was not held before: the pairs that moved.
        return frozenset(cid for cid, _ in self.held().items() - before.items())


@final
class RosterRelease:
    """Ask a roster to drop departed connections: the write that frees their names.

    Holds the roster's own drop and no state of the roster's, so the roster stays
    the one owner of what it names.
    """

    _drop: Callable[[Iterable[ConnectionId]], frozenset[ConnectionId]]
    __slots__ = ("_drop",)

    def __new__(
        cls, drop: Callable[[Iterable[ConnectionId]], frozenset[ConnectionId]]
    ) -> Self:
        self = super().__new__(cls)
        self._drop = drop
        return self

    def release(self, departed: Iterable[ConnectionId]) -> frozenset[ConnectionId]:
        """Drop *departed* connections; return the survivors whose name moved."""
        return self._drop(departed)
