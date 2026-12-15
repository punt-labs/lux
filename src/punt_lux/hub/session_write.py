"""SessionWrite — one registry write: the session it replaced and the one it stored.

The registry renews a connection's lease on every write, so a write is always a
``before`` and an ``after`` read at one instant. This value keeps the pair, and it
is what answers the two questions a caller owes the Hub: what the write did to the
Projects menu, and what it did to the connection's listener slot.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.client_session import ClientSession
from punt_lux.hub.menu_listing import MenuListing
from punt_lux.kernel.client_host import NO_HOSTS, ClientHost

if TYPE_CHECKING:
    from punt_lux.hub.callback_ports import CallbackListener
    from punt_lux.hub.menu_listing import PresenceChange
    from punt_lux.hub.registry_outcomes import ListenerAttachment
    from punt_lux.wire.model.client_identity import ClientIdentity

__all__ = ["Attachment", "SessionWrite"]


@final
@dataclass(frozen=True, slots=True)
class Attachment:
    """What taking a connection's listener slot did: to the slot, and to the menu."""

    slot: ListenerAttachment
    presence: PresenceChange
    restated: (
        bool  # whether the write changed who the session is, where from, or revived it
    )
    # The leg this attach took the slot from, or None if the slot was empty or the
    # same leg re-attached.
    displaced: CallbackListener | None = None


@final
@dataclass(frozen=True, slots=True)
class SessionWrite:
    """The session a write replaced (``None`` if new), the one it stored, and when.

    Built by :meth:`recorded` (and :meth:`seated`) for a write that renews, and
    directly as ``SessionWrite(before, after, now)`` by a write that already holds
    both sessions: a teardown or a callback registration.
    """

    # None: the connection was unregistered before this write.
    before: ClientSession | None
    after: ClientSession
    now: float

    @classmethod
    def recorded(
        cls,
        before: ClientSession | None,
        now: float,
        identity: ClientIdentity | None,
        host: ClientHost,
    ) -> Self:
        """Renew ``before`` at ``now`` (or start a session), declaring ``identity``.

        ``host`` is where the transport observed the contact from; it is recorded
        beside the identity, in the same write, so a resend triggered by
        identification already carries it.
        """
        base = before.renewed(now) if before is not None else ClientSession(now)
        seen = base.observed_from(host)
        return cls(
            before, seen if identity is None else seen.with_identity(identity), now
        )

    def seated(self, listener: CallbackListener) -> Self:
        """Return the write with the listener seated in the stored session's slot.

        The attach is the declaration plus the seating, so it is the recorded
        write that seats the listener: it already holds the session before and
        after, and when, so nothing is threaded through a second constructor.
        """
        return type(self)(self.before, self.after.attached(listener), self.now)

    @property
    def restated(self) -> bool:
        """Whether the write changed who the session is, where from, or that it lives.

        A repository-kind client may register no callback, so presence can hold
        while the connection has just been named; this is the signal that what
        the Hub shows of it -- its title and its host -- is owed a resend. A
        new distinct host counts: the popup's host row would otherwise stay stale.
        """
        before = self.before
        prior_identity = None if before is None else before.identity
        prior_hosts = NO_HOSTS if before is None else before.client_hosts
        return (
            prior_identity != self.after.identity
            or prior_hosts != self.after.client_hosts
            or self.revived
        )

    @property
    def revived(self) -> bool:
        """Whether the write ended a lapse: the session was not live, and now is.

        Labels resolve from live sessions only, so a frame whose owner lapsed
        unswept may hold a stale title; reviving the owner owes its scenes a
        resend whatever the menu heard, and whether or not it earns an entry.
        """
        before = self.before
        return (
            before is not None
            and not before.is_live(self.now)
            and self.after.is_live(self.now)
        )

    @property
    def presence(self) -> PresenceChange:
        """How the write changed who the Projects menu lists."""
        return MenuListing(self.before, self.now).change_to(
            MenuListing(self.after, self.now)
        )

    @property
    def attachment(self) -> Attachment:
        """The write read as taking the listener slot."""
        over_callbacks = self.before is not None and bool(self.before.callbacks)
        previous = None if self.before is None else self.before.listener
        return Attachment(
            "attached_over_callbacks" if over_callbacks else "attached",
            self.presence,
            self.restated,
            None if previous is self.after.listener else previous,
        )
