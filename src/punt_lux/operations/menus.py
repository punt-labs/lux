"""MenuOperations — the Hub-owned agent menu bar as one code path.

Menus are UI the agent submits, so the Hub owns them. ``set_menu`` admits the
caller through :class:`~punt_lux.operations.menu_arming.MenuArming` (identified,
inbox armed), records that session as the bar's owner — so two sessions never
clobber and a click routes back to the one that set it — and hands the whole
composed bar to the replicator, the same mark-and-replicate path a scene change
takes. ``list_menus`` reads the live bar with no reach-around, then appends the
callback menus (``Projects``, ``Terminals``, ``Services``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.menu_results import MenuList, Ok

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from punt_lux.hub.menu_registry import HubMenuRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.menu_arming import MenuArming
    from punt_lux.operations.ports import DirtyMarker
    from punt_lux.wire.model.menu_models import Menu
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.menu_results import SetMenuRequest

__all__ = [
    "CallbackMenuSource",
    "MenuDepartureSink",
    "MenuOperations",
    "MenuOperationsDeps",
]

# The Hub store's reentrant write lock, entered as a context manager. ``set_menu``
# holds it across the admit-liveness check AND the registry store so a departure
# cannot interleave between the gate and the write.
type WriteLock = Callable[[], AbstractContextManager[bool]]


class CallbackMenuSource(Protocol):
    """The read the menu surface composes into its bar — the callback menus."""

    def callback_menus(self) -> list[Menu]:
        """Return the ``Projects``, ``Terminals`` and ``Services`` menus, as built."""
        ...


@final
class MenuDepartureSink:
    """Withdraw a departed session's agent bar and re-push it, as a departure sink.

    The Hub's one shared sink, fired by the departure cascade on EVERY trigger —
    graceful disconnect and the lease timer alike. It prunes the owner's
    bar from the registry, then marks the menu bar dirty so the replicator
    re-reads the live set and re-pushes. Without the mark, the lease-lapse path
    prunes Hub memory but leaves the departed owner's entries rendered on the
    Display until some later push (the ghost-menu bug). It runs inside the
    departure coordinator's ``StoreLock``, so it only marks dirty — a
    non-blocking coalescing signal — and never sends under the lock; the
    replicator pushes outside it.
    """

    _registry: HubMenuRegistry
    _replicator: DirtyMarker
    __slots__ = ("_registry", "_replicator")

    def __new__(cls, registry: HubMenuRegistry, replicator: DirtyMarker) -> Self:
        self = super().__new__(cls)
        self._registry = registry
        self._replicator = replicator
        return self

    def __call__(self, connection_id: ConnectionId) -> None:
        """Prune the departed owner's bar, then mark the menu bar for re-push."""
        self._registry.drop_session(connection_id)
        self._replicator.mark_menus()

    def __eq__(self, other: object) -> bool:
        """Sinks over the same registry and replicator are one sink."""
        if not isinstance(other, MenuDepartureSink):
            return NotImplemented
        return (self._registry, self._replicator) == (
            other._registry,
            other._replicator,
        )

    def __hash__(self) -> int:
        return hash((MenuDepartureSink, id(self._registry), id(self._replicator)))


@final
@dataclass(frozen=True, slots=True)
class MenuOperationsDeps:
    """The collaborators :class:`MenuOperations` owns the agent menu bar through."""

    registry: HubMenuRegistry
    replicator: DirtyMarker
    callback_menus: CallbackMenuSource
    arming: MenuArming
    write_lock: WriteLock


@final
class MenuOperations:
    """Own the agent menu bar in the Hub; the replicator pushes every change."""

    _registry: HubMenuRegistry
    _replicator: DirtyMarker
    _callback_menus: CallbackMenuSource
    _arming: MenuArming
    _write_lock: WriteLock
    __slots__ = (
        "_arming",
        "_callback_menus",
        "_registry",
        "_replicator",
        "_write_lock",
    )

    def __new__(cls, deps: MenuOperationsDeps) -> Self:
        self = super().__new__(cls)
        self._registry = deps.registry
        self._replicator = deps.replicator
        self._callback_menus = deps.callback_menus
        self._arming = deps.arming
        self._write_lock = deps.write_lock
        return self

    def set_menu(
        self, request: SetMenuRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Record the caller's menu bar and push it, or return why not.

        Refuses an anonymous session (nothing anonymous owns a menu item); an
        admitted session's inbox is armed so a click has somewhere to land, and the
        bar is keyed under the caller so it neither clobbers nor is clobbered.

        The admit-liveness check AND the registry store run under one hold of the
        Hub store's write lock, so a departure cannot interleave between the gate
        and the write and leave an orphaned owner's bar behind (MO: menuOwner ⊆
        registered, modelled in ``docs/specs/menu_lifecycle.tex``). The lock is
        reentrant, so ``admit``'s own ``ensure_writer``/departure-sink binding
        nests fine; the push is flagged after the lock releases.
        """
        if isinstance(request, OpError):
            return request
        with self._write_lock():
            if not self._arming.admit(scope):
                return OpError.identification_required(
                    "declare an identity to own the menu items this session sets"
                )
            self._registry.set_menus(scope.connection_id, request.menus)
        self._push()
        return Ok()

    def list_menus(self) -> MenuList:
        """Return the live agent menu bar plus the callback menus."""
        menus = list(self._registry.menu_bar())
        menus.extend(self._callback_menus.callback_menus())
        return MenuList(menus=menus)

    def get_menu(self, label: str) -> Menu | OpError:
        """Return the one menu named ``label``, or a ``not_found`` error."""
        matches = filter(lambda m: m.label == label, self.list_menus().menus)
        return next(matches, self._not_found(label))

    def drop_session(self, connection_id: ConnectionId) -> None:
        """Prune the departed session's bar; the caller re-pushes.

        Correctness does not hinge on this — the registry filters to the live set
        at send time — but it reclaims the entry so a departed owner's bar cannot
        linger even in memory.
        """
        self._registry.drop_session(connection_id)

    @staticmethod
    def _not_found(label: str) -> OpError:
        return OpError(code="not_found", reason=f"menu {label!r} not found")

    def _push(self) -> None:
        """Flag the change; the replicator reads the registry fresh at send time."""
        self._replicator.mark_menus()
