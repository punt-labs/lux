"""PresenceWrites — every write to the registry's sessions, under the registry's lock.

A session's record, its lease, its listen leg and its menu callbacks decide who the
Projects menu lists, so each write owes the Hub a mark and a bound sink -- paid only
by ``ClientLifecycle``. The registry therefore hands this write surface away exactly
once, to the lifecycle (:meth:`HubClientRegistry.take_writes`), and keeps only reads.

One connection is shared by successive sessions of one identity, so a leg write is a
compare against the session occupying the slot: :meth:`attach`,
:meth:`register_callback`, and :meth:`detach` each make that compare-and-write one
critical section. The sessions, the roster and the lock are the registry's own,
shared by reference, so these writes and the registry's reads are serialized together.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.departure import Departure
from punt_lux.hub.leg_writes import Detachment, Registration
from punt_lux.hub.reaped import Reaped
from punt_lux.hub.session_write import SessionWrite
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.callback_ports import CallbackListener
    from punt_lux.hub.client_roster import RosterRelease
    from punt_lux.hub.client_session import ClientSession
    from punt_lux.hub.session_write import Attachment
    from punt_lux.kernel.client_host import ClientHost
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.session_callback import SessionCallback

logger = logging.getLogger(__name__)

__all__ = ["PresenceWrites"]


@final
class PresenceWrites:
    """Record, renew, discard, reap, and seat the registry's sessions."""

    _sessions: dict[ConnectionId, ClientSession]
    _roster: RosterRelease
    _lock: threading.Lock
    _clock: Callable[[], float]
    __slots__ = ("_clock", "_lock", "_roster", "_sessions")

    def __new__(
        cls,
        sessions: dict[ConnectionId, ClientSession],
        roster: RosterRelease,
        lock: threading.Lock,
        clock: Callable[[], float],
    ) -> Self:
        self = super().__new__(cls)
        self._sessions = sessions
        self._roster = roster
        self._lock = lock
        self._clock = clock
        return self

    def record(
        self,
        connection_id: ConnectionId,
        identity: ClientIdentity | None,
        host: ClientHost,
    ) -> SessionWrite:
        """Upsert the connection's session, renewing its lease and any identity.

        Any contact is a renewal: an existing session keeps its connect time
        and pushes its lease forward. The first call stamps the connect time.
        Returns the write, so the caller can read what it did to the menu and
        whether it named the connection.
        """
        with self._lock:
            write = SessionWrite.recorded(
                self._sessions.get(connection_id), self._clock(), identity, host
            )
            self._sessions[connection_id] = write.after
            return write

    def renew_if_registered(
        self, connection_id: ConnectionId, host: ClientHost
    ) -> SessionWrite | None:
        """Renew the lease iff already registered; a write must never register.

        The contact's ``host`` is recorded on the session it renews. ``None`` is
        a connection the registry does not hold: nothing was written.
        """
        with self._lock:
            before = self._sessions.get(connection_id)
            if before is None:
                return None
            write = SessionWrite.recorded(before, self._clock(), None, host)
            self._sessions[connection_id] = write.after
            return write

    def renew_logging_failure(
        self, connection_id: ConnectionId, host: ClientHost, during: str
    ) -> SessionWrite | None:
        """Renew as ``renew_if_registered`` does; a store failure is logged, not raised.

        ``during`` names the request being answered, for the log line. A
        ``ProgrammerError`` is still raised: it marks a broken invariant, not a
        lease the store could not renew. ``None`` is a connection not held, or a
        renewal that failed: nothing was written.
        """
        try:
            return self.renew_if_registered(connection_id, host)
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("lease renewal failed during %s", during)
            return None

    def discard(self, connection_id: ConnectionId) -> Departure:
        """Drop the registration, its identity, and the menu name it held.

        Returns the survivors whose name the release moved, and the leg the
        connection held, so the departure can end the calls pending on it.
        """
        with self._lock:
            removed = self._sessions.pop(connection_id, None)
            leg = None if removed is None else removed.listener
            return Departure(self._roster.release((connection_id,)), leg)

    def reap_lapsed(self, exclude: frozenset[ConnectionId] = frozenset()) -> Reaped:
        """Atomically find-and-remove every lapsed connection except ``exclude``.

        One lock hold: a renewal cannot slip between the find and the remove.
        """
        with self._lock:
            now = self._clock()
            lapsed = (
                frozenset(
                    cid
                    for cid, session in self._sessions.items()
                    if not session.is_live(now)
                )
                - exclude
            )
            removed = [self._sessions.pop(cid) for cid in lapsed]
            legs = tuple(
                session.listener for session in removed if session.listener is not None
            )
            return Reaped(lapsed, self._roster.release(lapsed), legs)

    def attach(
        self,
        connection_id: ConnectionId,
        identity: ClientIdentity,
        listener: CallbackListener,
        host: ClientHost,
    ) -> Attachment:
        """Install ``listener`` as the connection's leg, recording ``identity``.

        Records and takes the slot in one step; taking it clears the previous
        occupant's callbacks and reports ``attached_over_callbacks``, alongside how
        the write changed who the Projects menu lists.
        """
        with self._lock:
            write = SessionWrite.recorded(
                self._sessions.get(connection_id), self._clock(), identity, host
            ).seated(listener)
            self._sessions[connection_id] = write.after
            return write.attachment

    def detach(
        self, connection_id: ConnectionId, listener: CallbackListener
    ) -> Detachment:
        """Release the slot and its callbacks if ``listener`` still holds it.

        One critical section: a session superseded while suspended is
        genuinely ``kept``, but one the lease sweep already took is not. A
        release is returned with the write that made it, so the caller can settle
        what the withdrawal owes the Display.
        """
        with self._lock:
            session = self._sessions.get(connection_id)
            if session is None:
                return Detachment.nothing("released_with_session")
            released = session.detached(listener)
            if released is None:
                return Detachment.nothing("kept")
            self._sessions[connection_id] = released
            return Detachment.released(SessionWrite(session, released, self._clock()))

    def register_callback(
        self, connection_id: ConnectionId, callback: SessionCallback
    ) -> Registration:
        """Register ``callback`` on the connection's own leg, or say why not.

        The slot is read and written in one critical section, so the entry
        always belongs to whoever holds the connection. A connection that holds
        no leg, or no session, is ``superseded``: its entry could never be
        delivered a click. The session itself decides whether it accepts -- an
        anonymous or lapsed one declines.
        """
        with self._lock:
            now = self._clock()
            session = self._sessions.get(connection_id)
            if session is None or session.listener is None:
                return Registration.refused("superseded")
            updated = session.registering(callback, now)
            if updated is None:
                return Registration.refused("declined")
            self._sessions[connection_id] = updated
            return Registration.took(SessionWrite(session, updated, now), callback)
