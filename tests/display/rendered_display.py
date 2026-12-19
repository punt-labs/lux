"""A connection thread on a real socket, with a render loop beside it, for tests."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.display import RenderLoop
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.handoff import Handoff
from punt_lux.wire.model import AcceptedMessage, ConnectMessage, ReadyMessage
from punt_lux.wire.model.identity import HubId
from tests.display.connection.connection_harness import ServedDisplay

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import TracebackType

    from punt_lux.wire.model import Message
    from tests.display.connection.connection_harness import Peer

__all__ = ["RenderedDisplay"]

_STUB = HubId.stub().wire_token
_WAIT_SECONDS = 3.0
_QUIET_SECONDS = 0.3


@final
class RenderedDisplay:
    """A connection thread on a bound socket, and a render loop beside it."""

    served: ServedDisplay[PeerHandler]
    loop: RenderLoop

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        log = DisplayLog()
        self.served = ServedDisplay(
            PeerHandler.standard(log), record_error=log.record_error
        )
        self.loop = RenderLoop(
            "/tmp/test-lux-replies.sock",
            handoff=Handoff(self.served.thread.inbox, self.served.thread.outbox, log),
        )
        return self

    def __enter__(self) -> Self:
        self.served.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.served.__exit__(exc_type, exc, tb)

    def frame(self) -> None:
        """Take the top of one frame: apply what the connection thread handed over."""
        self.loop._intake.begin_frame()

    def swap(self) -> None:
        """Take a screenshot's capture and its reply, as a completed swap does."""
        self.loop._turn.before_swap()
        self.loop._turn.after_swap()

    def hub(self) -> Peer:
        """Dial as a Hub and wait for the greeting and the accept of the Connect."""
        peer = self.served.dial()
        assert isinstance(peer.receive_any(), ReadyMessage)
        peer.send(ConnectMessage(name="hub", kind="hub", hub_id=_STUB))
        assert isinstance(peer.receive_any(), AcceptedMessage)
        return peer

    def collect(
        self,
        peer: Peer,
        done: Callable[[list[Message]], bool],
    ) -> list[Message]:
        """Read ``peer``'s replies, taking frames, until ``done`` holds."""
        return self._read(peer, done, _WAIT_SECONDS)

    def settle(self, peer: Peer) -> list[Message]:
        """Read whatever else ``peer`` is sent over a short quiet window."""
        return self._read(peer, lambda _got: False, _QUIET_SECONDS)

    def _read(
        self, peer: Peer, done: Callable[[list[Message]], bool], seconds: float
    ) -> list[Message]:
        got: list[Message] = []
        deadline = time.monotonic() + seconds
        while not done(got) and time.monotonic() < deadline:
            self.frame()
            message = peer.receive_any(0.05)
            if message is not None:
                got.append(message)
        return got
