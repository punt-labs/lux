"""Ports the Hub replicator depends on — the display connection and its lifecycle.

The replicator is the sole writer to the display, but it does not own the
socket or the process. It reaches them through structural ports so the
concurrency logic is tested against fakes, not a live socket: ``DisplaySender``
(the fire-and-forget send surface, pinned to one dial), ``WriteSeatPort`` (where
senders are made), ``DisplayProbe`` (the isolation loop's ping, pinned to one
dial), ``ClientProvider`` (connects, hands out the seat and the death queue once,
drops a dead dial, waits), ``DisplayLifecycle`` (kills a wedged display; its service
unit respawns it), and ``DirtyMarker`` (the queue-only side a fresh-connect hook marks
after declaring its manifest, DES-068).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from punt_lux.hub.disconnected_retry import ReconnectWaiter
from punt_lux.wire.model.scene_presentation import ScenePusher

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from punt_lux.hub.death_queue import StallBook
    from punt_lux.hub.dial_death import DialDeath
    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.wire.model import CallbackMenuMessage
    from punt_lux.wire.model.ids import SceneId

__all__ = [
    "CallbackMenuReader",
    "ClientProvider",
    "DeathQueuePort",
    "DirtyMarker",
    "DisplayLifecycle",
    "DisplayProbe",
    "DisplaySender",
    "MenuReader",
    "ReconnectPort",
    "WriteSeatPort",
]


@runtime_checkable
class CallbackMenuReader(Protocol):
    """The live ``Projects`` menu, read fresh at send time.

    Composed from the session registry, so whatever sessions are in lease when
    the send runs is what the display renders -- the same read-at-send
    discipline the agent bar uses, with no payload to go stale.
    """

    def callback_menu_wire(self) -> list[dict[str, object]]:
        """Return the uniform ``Projects`` menu as wire payloads."""
        ...


@runtime_checkable
class MenuReader(Protocol):
    """The registry's read side for the replicator — a consistent wire snapshot.

    The worker reads this fresh at send time, so whatever the registry holds when
    the send runs is what the display receives; a stale payload can never be
    resent because there is no payload to go stale.
    """

    def wire_snapshot(self) -> tuple[Mapping[str, object], ...]:
        """Return the agent menu bar as wire payloads, read atomically."""
        ...


@runtime_checkable
class DisplaySender(ScenePusher, Protocol):
    """A connection the replicator sends whole scenes and menus over.

    Extends ``ScenePusher`` (``send_scene``) with the two menu writes so the
    replicator is the sole writer of the menu state: ``set_menu`` for the agent
    menu bar and ``set_callback_menus`` for the ``Projects`` menu. It is pinned to
    one dial, which a failed send names to drop.
    """

    @property
    def dial(self) -> DialRef:
        """The dial every send goes out on: what a failed send names to drop."""
        ...

    def set_menu(self, menus: list[dict[str, object]]) -> None:
        """Replace the display's agent menu bar with the given wire menus."""

    def set_callback_menus(self, message: CallbackMenuMessage) -> None:
        """Replace the display's Projects menu."""


@runtime_checkable
class WriteSeatPort(Protocol):
    """Where senders are made: the replicator's one way to write to the display."""

    def current(self) -> DisplaySender:
        """Pin a sender to the active dial."""
        ...


@runtime_checkable
class DisplayProbe(Protocol):
    """The isolation loop's ping of the display, pinned to one dial."""

    @property
    def dial(self) -> DialRef:
        """The dial the probe goes out on: what a failed probe names to drop."""
        ...

    def await_acks(self, timeout: float) -> bool:
        """Wait for the display to accept every frame written to this dial.

        The synchronous check between consecutive singleton sends: it makes the
        display take scene N (accept it, or die holding it) before N+1 goes out, so a
        death leaves a ledger of one scene. ``False``: no accept came in time. Raising
        OSError is a failure of the dial, and the caller propagates it.
        """
        ...


@runtime_checkable
class DeathQueuePort(Protocol):
    """The deaths dials left and nobody has charged: the charger's alone."""

    def take(self) -> DialDeath | None:
        """Take the oldest death ready to charge."""
        ...

    def put_back(self, death: DialDeath) -> None:
        """Return a death whose charge failed: it is the next one taken."""

    @property
    def stalls(self) -> StallBook:
        """The unjudged dials whose deaths the queue holds back."""
        ...


@runtime_checkable
class ReconnectPort(ReconnectWaiter, Protocol):
    """The reconnect wait, and the stop that wakes it past the disconnected backoff."""

    @property
    def stopping(self) -> bool:
        """Whether a stop has been requested: a waiter must give up, not retry."""
        ...

    @property
    def reconnect_generation(self) -> int:
        """Snapshot BEFORE a dial attempt, so a racing reconnect is caught."""
        ...

    def interruption(
        self, since_gen: int
    ) -> Literal["none", "reconnected", "stopping"]:
        """Report what interrupted since ``since_gen``; a stop wins."""
        ...

    def request_stop(self) -> None:
        """Wake a parked ``wait_for_reconnect``; latches permanently."""


@runtime_checkable
class ClientProvider(Protocol):
    """Connects the display, hands out its write seat once, drops a dead dial, waits."""

    # PY-TS-14 OK: None is the dial's own default connect timeout, five seconds.
    def asks(self, connect_timeout: float | None = None) -> DisplayProbe:
        """Connect if the dial is gone, and return a probe pinned to the dial in use.

        ``connect_timeout`` bounds a redial made by this call; ``None`` keeps the
        dial's own default.

        Raises ``DisplayNotConnectedError`` if no display can be reached.
        """
        ...

    def take_writer(self) -> WriteSeatPort:
        """Hand over the seat senders are made at; asked once, by the one writer."""
        ...

    def drop(self, dial: DialRef) -> None:
        """Retire ``dial`` if still current, so the next ``asks`` binds afresh."""

    def drop_unresponsive(self, dial: DialRef) -> None:
        """Retire ``dial``, open but silent: its ledger is charged and carried on."""

    def forgive(self, dial: DialRef) -> None:
        """Withdraw the death ``dial`` left as unresponsive: its display was late."""

    def take_deaths(self) -> DeathQueuePort:
        """Hand over the queue of display deaths; asked once, by the one charger."""
        ...

    @property
    def reconnects(self) -> ReconnectPort:
        """The wait that paces a replicator while there is no display."""
        ...


@runtime_checkable
class DisplayLifecycle(Protocol):
    """Kills a wedged display; its own service unit respawns it.

    The Hub used to both reap and respawn — a second supervisor racing the
    launchd/systemd unit that now owns respawn. Its remaining role is killing.
    """

    def reap_unless(self, abandon: Callable[[int], bool], timeout: float = ...) -> bool:
        """Terminate the socket's current owner by its peer credential, unless told.

        ``abandon`` is asked with the owner's pid, once resolved and just before
        the kill, under the lock that holds the owner steady, so a stop or a
        reconnect that landed since the caller decided is never missed. ``True``
        leaves it be.
        Returns whether the owner was actually signalled: not when abandoned, when no
        owner was running, or when the owner changed while deciding.
        """
        ...


@runtime_checkable
class DirtyMarker(Protocol):
    """Marks scenes and the menu dirty on the replicator, queue-only.

    ``ClientRegistry``'s connect-success hook (DES-068) marks through this
    port after declaring a fresh connection's manifest, so the display's
    content catches up to what the manifest just told it the Hub holds.
    """

    def mark_dirty(self, scene_id: SceneId) -> None:
        """Signal that ``scene_id`` changed. Queue-only — never sends."""

    def mark_menus(self) -> None:
        """Signal that the menu registry changed. Queue-only — never sends."""
