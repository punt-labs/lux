"""Display process facade: named replicas, never child processes."""

from __future__ import annotations

from collections.abc import Callable, Collection
from typing import TYPE_CHECKING, ClassVar

from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.remote_pool import RemotePool

if TYPE_CHECKING:
    from punt_lux.display.terminal.idling_decision import IdlingDecision
    from punt_lux.display.terminal.remote import RemoteSession
    from punt_lux.wire.stream.rename_request import RenameAnswer


class RemoteSessions:
    """The render thread's terminal replicas, as the paint callbacks reach them.

    The render loop installs the pool it feeds from the connection thread; until
    then a pool with no connection thread behind it stands in.
    """

    _pool: ClassVar[RemotePool] = RemotePool(Handoff.detached())

    @classmethod
    def install(cls, pool: RemotePool) -> None:
        cls._pool = pool

    @classmethod
    def get(cls, name: str) -> RemoteSession:
        return cls._pool.get(name)

    @classmethod
    def rename(
        cls, session: str, label: str, answer: Callable[[RenameAnswer], None]
    ) -> None:
        cls._pool.rename(session, label, answer)

    @classmethod
    def retain_only(cls, names: Collection[str]) -> None:
        """Release every replica whose terminal element has left the scenes."""
        cls._pool.retain_only(names)

    @classmethod
    def pump_frame(cls) -> IdlingDecision:
        return cls._pool.pump_frame()

    @classmethod
    def close_all(cls) -> None:
        """Release only the Display's connection and replicas."""
        cls._pool.close()
