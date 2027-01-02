"""CallbackOperations — register menu callbacks.

A menu item is a session's callback. This concern owns the Hub-side move of the
callback model that is a write: a push-reachable, identified session *registers*
a callback (a menu write the replicator pushes). The *menu build*, which reads the
live sessions into the ``Projects`` and ``Services`` menus, is the
read of :class:`~punt_lux.hub.callback_menu.CallbackMenuReplica`. Routing a click
to the owning session's live listener is the ``CallbackRouter``'s own move,
driven from the interaction dispatch, not from this facade; this concern only
*peeks* at what a router has buffered, through :meth:`pending_callbacks`.

Registration has two preconditions and refuses rather than half-granting either.
The connection must hold a listen leg, because a menu item that cannot be
delivered by push cannot launch at the speed a menu implies. And the session must
have identified, so nothing anonymous owns a menu item. Both are the session
registry's to answer — the leg, the identity, and the lease all live on the
session — so this concern keeps no duplicate of any of them, and the leg it reads
to decide the first goes back to the registry as the condition the write commits
under.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.room_delivery import RoomBinding
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.menu_results import Ok

if TYPE_CHECKING:
    from punt_lux.hub.callback_hold import CallbackRouter
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.registry_outcomes import CallbackRegistration
    from punt_lux.operations.ports import DirtyMarker
    from punt_lux.operations.room_requests import RoomAccess
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.callbacks import (
        RegisterCallbackRequest,
        UnregisterCallbackRequest,
    )

__all__ = ["CallbackOperations"]

# What a caller that cannot be pushed to is told, naming both the requirement and
# the way to meet it. A session reaching the Hub over MCP or a one-shot REST call
# has no leg a click can arrive on; a session's applet holds one.
# One value: no leg at the gate, and a leg that went between the gate and the
# write, leave the caller in exactly the same position.
_PUSH_REQUIRED = OpError(
    code="push_required",
    reason="this connection holds no listen leg, so a click on the menu item could "
    "never reach it; register from a connection holding luxd's /ws leg — a "
    "session's applet, or a client built with LuxClient.listener",
)


@final
class CallbackOperations:
    """Register callbacks, route their clicks, and re-push the menu."""

    _lifecycle: ClientLifecycle
    _router: CallbackRouter
    _replicator: DirtyMarker
    _rooms: RoomAccess | None
    __slots__ = ("_lifecycle", "_replicator", "_rooms", "_router")

    def __new__(
        cls,
        lifecycle: ClientLifecycle,
        router: CallbackRouter,
        replicator: DirtyMarker,
        rooms: RoomAccess | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._lifecycle = lifecycle
        self._router = router
        self._replicator = replicator
        self._rooms = rooms
        return self

    def register_callback(
        self, request: RegisterCallbackRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Register the caller's callback and mark the menu, or return why not.

        Two preconditions, in the order that tells the caller the most. First the
        connection must be push-reachable — a menu item must launch in the time a
        user reads as instant, which only a held listen connection can promise —
        because no identity fixes a caller that could never be told its item was
        clicked. Then the session must have identified, refused with the same
        challenge a scene write returns, so nothing anonymous owns a menu item.
        A registration that took changes the menu; the lifecycle step marks it in
        the same hold. That step also reads the leg and writes the callback under
        one store hold, since this runs on an MCP or REST thread and the leg lives
        on the loop: a teardown or reconnect must not land between the two. It binds
        the shared sink too, so nothing here compares or remembers.
        """
        if isinstance(request, OpError):
            return request
        callback = request.callback
        with self._lifecycle.exclusive():
            if not self._allows_entry(
                scope, callback.id, frame_matches=callback.frame_id == callback.id
            ):
                return OpError(code="rejected", reason="Files entry unavailable")
            outcome = self._lifecycle.register_callback(
                scope.connection_id, callback, scope.client_host
            )
            if outcome == "registered":
                self._bind(scope, callback.id)
            return self._registered(outcome)

    def _allows_entry(
        self, scope: Scope, callback_id: str, *, frame_matches: bool = True
    ) -> bool:
        """Check both Files operations under the lock that commits the change."""
        if not self._rooms:
            return True
        files = self._rooms.store.files
        if not (scope.files_session or files.serves(scope.connection_id)):
            return True
        return files.authentic(scope) and files.valid(callback_id) and frame_matches

    def _bind(self, scope: Scope, callback_id: str) -> None:
        """Record the placement for precisely the leaf that was registered."""
        if not self._rooms:
            return
        leaf = CallbackInvocation(scope.connection_id, callback_id)
        binding = (
            RoomBinding(self._rooms, scope, None, terminal_launcher=True)
            if TerminalMaintenance.permits(scope.connection_id)
            else RoomBinding.register(self._rooms, scope)
        )
        self._router.bind(leaf, binding)

    def unregister_callback(
        self, request: UnregisterCallbackRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Withdraw the caller's own callback; one already gone is ``Ok``.

        It acts on the caller's connection alone, so no other client's entry can
        be named. A click already routed is still delivered.
        """
        if isinstance(request, OpError):
            return request
        with self._lifecycle.exclusive():
            if not self._allows_entry(scope, request.callback_id):
                return OpError(code="rejected", reason="Files entry unavailable")
            self._lifecycle.unregister_callback(
                scope.connection_id, request.callback_id, scope.client_host
            )
            self._router.unbind(
                CallbackInvocation(scope.connection_id, request.callback_id)
            )
        return Ok()

    @staticmethod
    def _registered(outcome: CallbackRegistration) -> Ok | OpError:
        """Turn a registration outcome into its result; the lifecycle marked it."""
        if outcome == "superseded":
            return _PUSH_REQUIRED
        if outcome == "invalid_project":
            return OpError(
                code="invalid_request",
                reason="only the terminal service can place a launcher in Projects",
            )
        if outcome == "declined":
            return OpError.identification_required(
                "declare an identity to own the menu callbacks this session registers"
            )
        return Ok()

    def pending_callbacks(self, *, scope: Scope) -> tuple[CallbackInvocation, ...]:
        """Return the caller's held callback invocations without clearing them.

        Exposes :meth:`CallbackRouter.pending` at the facade so a client that
        wants to *observe* what has been buffered for its session -- without
        taking delivery of it -- can do so through the one code path every
        surface calls into. Delivery still goes through the listen leg's
        ``take`` drain; ``pending`` is a peek, not a poll.
        """
        return self._router.pending(scope.connection_id)

    def drop_session(self) -> None:
        """Re-push the menu after a session departs so its submenu vanishes.

        The departed session is removed from the live set by the disconnect
        cascade; the callback menu reads that set fresh at send time, so a single
        ``mark_menus`` here is enough to drop the session's submenu from the
        display — no per-session bookkeeping, the same read-at-send discipline the
        agent bar uses.
        """
        self._replicator.mark_menus()
