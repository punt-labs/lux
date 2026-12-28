"""Display process facade: named replicas, never child processes."""

from __future__ import annotations

from collections.abc import Callable, Collection
from typing import TYPE_CHECKING, ClassVar

from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.terminal.idling_decision import IdlingDecision
    from punt_lux.display.terminal.input_hold import InputHold
    from punt_lux.display.terminal.remote import RemoteSession
    from punt_lux.wire.stream.rename_request import RenameAnswer


class RemoteSessions:
    """The render thread's terminal replicas, as the paint callbacks reach them.

    The render loop installs the pools it feeds from the connection thread; until
    then pools with no connection thread behind them stand in. A terminal is the
    owning Hub's: the paint names it by the Hub of the scene being painted.
    """

    _pools: ClassVar[RemotePools] = RemotePools(Handoff.detached())
    _painting: ClassVar[HubId] = HubId.stub()

    @classmethod
    def install(cls, pools: RemotePools) -> None:
        cls._pools = pools

    @classmethod
    def enter_scene(cls, hub: HubId) -> None:
        """Take ``hub`` as the owner of every terminal painted from here on."""
        cls._painting = hub

    @classmethod
    def get(cls, name: str) -> RemoteSession:
        return cls._pools.get(HubScopedKey(cls._painting, name))

    @classmethod
    def input_hold(cls) -> InputHold:
        return cls._pools.input_hold

    @classmethod
    def rename(
        cls,
        terminal: HubScopedKey,
        label: str,
        answer: Callable[[RenameAnswer], None],
    ) -> None:
        cls._pools.rename(terminal, label, answer)

    @classmethod
    def retain_only(cls, terminals: Collection[HubScopedKey]) -> None:
        """Release every replica whose terminal element has left the scenes."""
        cls._pools.retain_only(terminals)

    @classmethod
    def pump_frame(cls) -> IdlingDecision:
        return cls._pools.pump_frame()

    @classmethod
    def close_all(cls) -> None:
        """Release only the Display's connections and replicas."""
        cls._pools.close()
