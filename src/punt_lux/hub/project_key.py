"""ProjectKey: which Projects submenu a session's commands appear under.

The Projects menu has one submenu per checkout (DES-103 decision 2). Every
session that declares a repository on one host shares the submenu keyed by that
host and the repository's full declared path, so two sessions in ``~/work/lux``
read as one ``lux``, while ``~/work/lux`` and ``~/forks/lux``, or one path on two
machines, are different submenus. A session with no repository keeps the
submenu its roster name gives it (voxd, headless applet siblings), which
:class:`~punt_lux.wire.model.top_menu.TopMenu` lists under Services, not Projects.

This is separate from the roster's name for the session, which keeps its own
number so frame titles still tell sessions apart (DES-100).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.menu_group_key import MenuGroupKey
from punt_lux.kernel.local_host import LocalHost

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity

__all__ = ["ProjectKey"]


@final
class ProjectKey:
    """The submenu one session's commands go under, hashable and comparable."""

    _payload: tuple[str, ...]
    __slots__ = ("_payload",)

    def __new__(cls, payload: tuple[str, ...]) -> Self:
        self = super().__new__(cls)
        self._payload = payload
        return self

    @classmethod
    def of(cls, connection_id: ConnectionId, identity: ClientIdentity) -> Self:
        """Return the submenu key for *connection_id* declaring *identity*."""
        checkout = identity.checkout
        if checkout is not None:
            return cls(("checkout", LocalHost.canonical(identity.host), checkout))
        return cls(("session", *MenuGroupKey.of(connection_id, identity).payload))

    @property
    def identity(self) -> str:
        """The key as one string the wire carries, its parts joined by a unit separator.

        A checkout's starts ``checkout``; every Hub on the machine that relays
        the checkout sends the same one, which is how the Display tells they are
        one project. A headless client's starts ``session``.
        """
        return "\x1f".join(self._payload)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ProjectKey) and self._payload == other._payload

    def __hash__(self) -> int:
        return hash((ProjectKey, self._payload))

    def __repr__(self) -> str:
        return f"ProjectKey({self._payload!r})"
