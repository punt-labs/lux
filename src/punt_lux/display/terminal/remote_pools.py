"""RemotePools -- the replicas of every Hub's terminals, one pool per Hub."""

from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.link_arrivals import (
    TerminalDeparted,
    TerminalOffered,
)
from punt_lux.display.terminal.idling_decision import IdlingDecision
from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.remote_pool import RemotePool

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from punt_lux.display.connection.link_arrivals import HubTerminalArrival
    from punt_lux.display.handoff import Handoff
    from punt_lux.display.terminal.lost_keys import LostKeys
    from punt_lux.display.terminal.remote import RemoteSession
    from punt_lux.wire.model.hub_id import HubId
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey
    from punt_lux.wire.model.messages.menu import ThemeName
    from punt_lux.wire.stream.rename_request import RenameAnswer

__all__ = ["RemotePools"]


@final
class RemotePools:
    """Name each terminal by its owning Hub and session; no pool serves another's."""

    _handoff: Handoff
    _link_ids: count[int]  # shared, so a retired pool's arrivals match no successor
    _pools: dict[HubId, RemotePool]
    _themes: tuple[ThemeName, ...]  # empty until the Display is dressed
    _pauses: InputPauses  # one for all: typing can move between Hubs
    __slots__ = ("_handoff", "_link_ids", "_pauses", "_pools", "_themes")

    def __new__(
        cls,
        handoff: Handoff,
        pauses: InputPauses | None = None,  # PY-TS-14 OK: None is its own
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = handoff
        self._link_ids = count(1)
        self._pools = {}
        self._themes = ()
        self._pauses = pauses or InputPauses()
        return self

    def of(self, hub: HubId) -> RemotePool:
        """Return ``hub``'s pool, making and dressing it on first use."""
        if (pool := self._pools.get(hub)) is None:
            pool = RemotePool(
                self._handoff, hub, self._pauses.for_hub(hub), link_ids=self._link_ids
            )
            self._pools[hub] = pool
            for theme in self._themes:
                pool.wear(theme)
        return pool

    def identified(self, hub: HubId, instance_id: str) -> None:
        """Note the instance ID ``hub`` declared; its terminals' pauses follow it."""
        self._pauses.identified(hub, instance_id)

    @property
    def lost_keys(self) -> LostKeys:
        """Return the watch for keys that no terminal could take."""
        return self._pauses.keys

    def existing(self, terminal: HubScopedKey) -> RemoteSession:
        """Read a prepared terminal without starting a pool or connection."""
        return self._pools[terminal.hub].existing(terminal.local)

    def get(self, terminal: HubScopedKey) -> RemoteSession:
        return self.of(terminal.hub).get(terminal.local)

    def rename(
        self,
        terminal: HubScopedKey,
        label: str,
        answer: Callable[[RenameAnswer], None],
    ) -> None:
        self.of(terminal.hub).rename(terminal.local, label, answer)

    def wear(self, theme: ThemeName) -> None:
        self._themes = (theme,)
        for pool in self._pools.values():
            pool.wear(theme)

    def retain_only(self, terminals: Collection[HubScopedKey]) -> None:
        for hub, pool in self._pools.items():
            pool.retain_only({t.local for t in terminals if t.hub == hub})

    def apply(self, addressed: HubTerminalArrival) -> None:
        """Apply one arrival to the pool of the Hub it came from.

        Only an offered connection makes a pool: a late arrival for a retired
        one is dropped.
        """
        match addressed.arrival:
            case TerminalOffered():
                self.of(addressed.hub)
            case TerminalDeparted():
                self._retire(addressed.hub)
            case arrival:
                if (pool := self._pools.get(addressed.hub)) is not None:
                    pool.apply(arrival)

    def _retire(self, hub: HubId) -> None:
        """Forget a departed Hub's pool, unless a scene still shows its terminals."""
        if (pool := self._pools.get(hub)) is not None and pool.is_empty:
            del self._pools[hub]
            pool.close()

    def pump_frame(self) -> IdlingDecision:
        decisions = [pool.pump_frame() for pool in self._pools.values()]
        return IdlingDecision(
            busy=any(d.busy for d in decisions),
            has_live_session=any(d.has_live_session for d in decisions),
            quiet_for=min((d.quiet_for for d in decisions), default=float("inf")),
        )

    def close(self) -> None:
        for pool in self._pools.values():
            pool.close()
