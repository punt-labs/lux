"""The key that says which numbered name a connection holds in the roster.

Naming is per session, and the Projects submenu is per checkout; this key is the
naming half (DES-064, DES-067). Two applet connections sharing
``(host, repo, session_pid)`` share a name, so their key compares equal; a
process id means nothing across machines, so the host is part of the session.
Every other kind is keyed by connection id, so two sessions in one repository
are still ``lux`` and ``lux (2)`` in frame titles and the Details popup
(DES-100). Which submenu they share is :class:`ProjectKey`'s question, not this
one's.

Repo is the declared path rather than ``menu_label``, so a headless applet
(``repo=None``) with two siblings under one session still groups: its
``menu_label`` falls back to its friendly name, else the four-part ``name``,
which differs between siblings.
"""

from __future__ import annotations

import logging
from typing import Self, final

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.applet_name_format import session_pid_from_name
from punt_lux.wire.model.client_identity import ClientIdentity

__all__ = ["MenuGroupKey"]

logger = logging.getLogger(__name__)

# The discriminator tags: one bucket for grouped applet siblings, one for
# every other kind (which always gets its own name).
_APPLET_TAG = "applet"
_CLIENT_TAG = "client"


@final
class MenuGroupKey:
    """The numbered name one connection holds, hashable and comparable."""

    _payload: tuple[str, ...]
    __slots__ = ("_payload",)

    def __new__(cls, payload: tuple[str, ...]) -> Self:
        self = super().__new__(cls)
        self._payload = payload
        return self

    @property
    def payload(self) -> tuple[str, ...]:
        """The tagged fields that make two keys equal."""
        return self._payload

    @classmethod
    def of(cls, connection_id: ConnectionId, identity: ClientIdentity) -> Self:
        """Return the numbered name *connection_id* holds under *identity*.

        This is the naming key, not the submenu key (see :class:`ProjectKey`):
        two sessions in one checkout have two keys and so two names. Applet
        connections in one session share a key; every other kind is its own. An
        applet whose name does not parse — construction bypassed the
        ClientIdentity model validator, or a legacy wire payload — falls back to
        per-connection grouping and logs a warning so the failure surfaces in
        luxd's log instead of a silent misgrouping.
        """
        if identity.kind == "applet":
            pid = session_pid_from_name(identity.name)
            if pid is not None:
                return cls(
                    (
                        _APPLET_TAG,
                        LocalHost.canonical(identity.host),
                        identity.repo or "",
                        format(pid, "x"),
                    )
                )
            logger.warning(
                "connection %s (identity %r) has an unparseable applet name %r; "
                "grouping falls back to per-connection",
                connection_id,
                identity,
                identity.name,
            )
        return cls((_CLIENT_TAG, str(connection_id)))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, MenuGroupKey) and self._payload == other._payload

    def __hash__(self) -> int:
        return hash((MenuGroupKey, self._payload))

    def __repr__(self) -> str:
        return f"MenuGroupKey({self._payload!r})"
